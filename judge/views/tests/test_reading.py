from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.conf import settings
from django.contrib.flatpages.models import FlatPage
from django.contrib.redirects.models import Redirect
from django.contrib.sites.models import Site
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from lxml.html import fromstring

from judge.jinja2.reference import has_guide, indexed_article, reference
from judge.jinja2.statement import group_samples, statement_body
from judge.models import Judge, Language, License, ProblemTranslation, Submission
from judge.models.tests.util import create_problem, create_solution, create_user
from judge.utils.pdfoid import render_statement_pdf


class ArticleIndexTests(SimpleTestCase):
    def test_empty_and_short_articles_do_not_show_a_directory(self):
        for markup in ['', '<p>Hello</p>', '<h2>One</h2>' * 3 + '<h2> </h2>']:
            with self.subTest(content=markup):
                self.assertFalse(indexed_article(markup)[1])

    def test_preserve_anchors_and_avoid_duplicate_targets(self):
        article, sections = indexed_article(
            '<p id="section-1"></p><h2>A &amp; <code>B</code></h2><h2 id="start">Start</h2>'
            '<h2 id="old">Repeated</h2><h2 id="old">Repeated</h2><h2 id="article-title">End</h2>'
            '<blockquote><h2>Quoted</h2></blockquote>',
        )
        self.assertEqual(len(sections), 5)
        self.assertEqual(sections[0][1], 'A & B')
        self.assertEqual(sections[1], ('start', 'Start'))
        self.assertEqual(len(article.xpath('.//@id')), len(set(article.xpath('.//@id'))))
        for target, title in sections:
            self.assertNotIn(target, ('section-1', 'article-title'))
            nodes = article.xpath('./h2[@id=$id and @tabindex="-1"]', id=target)
            self.assertEqual([node.text_content() for node in nodes], [title])


class StatementExampleTests(SimpleTestCase):
    def test_vietnamese_sample_labels_generated_by_the_importer(self):
        body = fromstring('<div><h2>Ví dụ vào</h2><pre>1</pre><h2>Ví dụ ra</h2><pre>2</pre></div>')
        self.assertEqual(group_samples(body, 'demo'), 'examples-demo')
        self.assertEqual(body.xpath('.//*[@data-sample]/@data-sample'), ['input', 'output'])

    def test_imported_labels_only_pair_inside_an_example_section(self):
        for section, left, right in [
            ('Ví dụ', 'Dữ liệu', 'Kết quả'), ('Test', 'Input', 'Output'), ('Example #2', 'Input 2', 'Output #2:'),
            ('VÍ DỤ 1:', 'Dữ liệu vào', 'Dữ liệu ra'), ('Samples', 'Đầu vào', 'Đầu ra'),
            ('<strong>Ví dụ</strong>', 'Dữ liệu  vào', 'Kết quả'),
        ]:
            with self.subTest(section=section):
                body = fromstring(
                    f'<div><h2>Examples</h2><h3>{section}</h3>'
                    f'<h4>{left}</h4><pre><code>   2\n&lt;3\n</code></pre><h4>{right}</h4><pre>4</pre>'
                    '<h2>Notes</h2><h3>Input</h3><pre>unrelated</pre><h3>Output</h3><pre>code</pre></div>',
                )
                original = body.text_content()
                self.assertEqual(group_samples(body, 'demo'), 'examples-demo')
                self.assertEqual(body.text_content(), original)
                self.assertEqual(body.xpath('./div[@class="sample-pair"]//pre/text()'), ['4'])
                self.assertEqual(body.xpath('.//code/text()'), ['   2\n<3\n'])
                self.assertEqual(body.xpath('./pre/text()'), ['unrelated', 'code'])

    def test_ambiguous_examples_are_never_inferred(self):
        for fragment in (
            '<h2>Test format</h2>', '<h2>Input</h2>', '<h2>Examples</h2><h2>Notes</h2>',
            '<h2>Ví dụ</h2><h3>Giải thích</h3>', '<h2>Other</h2><h3>Test</h3><h3>Notes</h3>',
        ):
            body = fromstring(f'<div>{fragment}<h4>Input</h4><pre>x</pre><h4>Output</h4><pre>y</pre></div>')
            self.assertIsNone(group_samples(body, 'demo'))
        for output in (
            '<h3>Output 2</h3>', '<h4>Output 1</h4>', '<p>Note</p><h3>Output 1</h3>',
            '<h3>Output 1</h3><span>Other text</span>',
        ):
            body = fromstring(f'<div><h2>Test</h2><h3>Input 1</h3><pre>1</pre>{output}<pre>2</pre></div>')
            self.assertIsNone(group_samples(body, 'demo'))
            self.assertFalse(body.xpath('.//div[@class="sample-pair"]'))

    def test_numbers_must_agree_with_an_explicit_example_heading(self):
        for section in ('Example #3', 'Ví dụ 3'):
            body = fromstring(f'<div><h2>{section}</h2><h3>Input 2</h3><pre>a</pre>'
                              '<h3>Output 2</h3><pre>b</pre></div>')
            self.assertIsNone(group_samples(body, 'demo'))
            self.assertFalse(body.xpath('.//*[@data-sample]'))

    def test_colliding_anchors_leave_each_example_reachable(self):
        body = fromstring('<div><p id="examples-demo"></p>' +
                          '<h3 id="repeat">Sample input</h3><pre>a</pre><h3>Sample output</h3><pre>b</pre>' * 3 +
                          '</div>')
        first = group_samples(body, 'demo')
        anchors = body.xpath('./div[@class="sample-pair"]//h3[@tabindex="-1"]/@id')
        self.assertEqual(len(anchors), 3)
        self.assertEqual(anchors[0], first)
        self.assertEqual(len(set(body.xpath('.//@id'))), 4)

    def test_matching_examples_preserve_text_anchors_and_order(self):
        body = fromstring(
            '<div><h2>Sample input 1</h2><pre>first</pre><p>Explanation</p>'
            '<h3 id="case2">Dữ liệu vào mẫu #2:</h3><pre><code>  2\n 1  3 </code></pre>'
            '<h3>Kết quả mẫu 2</h3><pre>4</pre>trailing text'
            '<h4>Sample input</h4><pre>5</pre><h4>Sample output</h4><pre>6</pre></div>',
        )
        original = body.text_content()
        self.assertEqual(group_samples(body, 'demo'), 'case2')
        links = body.xpath('./div[@class="sample-navigation"]')
        self.assertEqual([link.find('a').get('href') for link in links], ['#examples-demo-2', '#case2'])
        for link in links:
            link.drop_tree()
        self.assertEqual(body.text_content(), original)
        self.assertEqual(len(body.xpath('./div[@class="sample-pair"]')), 2)
        self.assertEqual(body.xpath('.//h3[@tabindex="-1"]/@id'), ['case2'])
        self.assertEqual(body.xpath('./div[1]/following-sibling::text()[1]'), ['trailing text'])
        self.assertEqual(body.xpath('.//code/text()'), ['  2\n 1  3 '])

    def test_skip_unrelated_code_and_do_not_merge_incomplete_pairs(self):
        for html in [
            '<h2>Input</h2><pre>1</pre><h2>Output</h2><pre>2</pre>',
            '<blockquote><h2>Sample input</h2><pre>1</pre></blockquote>',
            '<h2>Sample output</h2><p>Not a code block</p>',
        ]:
            self.assertIsNone(group_samples(fromstring('<div>%s</div>' % html), 'demo'))
        for separator in ['<h3>Sample output #1</h3>', '<h2>Sample output #2</h2>',
                          'Explanation<h2>Sample output #1</h2>']:
            body = fromstring('<div id="other"><i id="examples-demo"></i>'
                              '<h2>Sample input #1</h2><pre>1</pre>%s<pre>2</pre></div>' % separator)
            self.assertEqual(group_samples(body, 'demo'), 'examples-demo-')
            self.assertFalse(body.xpath('.//div[@class="sample-pair"]'))


class ReadingPageTests(TestCase):
    fixtures = ['language_all.json']

    @classmethod
    def setUpTestData(cls):
        cls.editor = create_user('reader', is_staff=True, user_permissions=['change_flatpage', 'change_license'])
        cls.license = License.objects.create(
            key='simple', name='Open licence', link='https://example.org/terms',
            text='# Attribution\n\nCredit the source.',
        )
        cls.problem = create_problem('demo', name='Example', is_public=True, license=cls.license,
                                     description='# Input\n\n[Notes](/about/)', sample_input='2 < 3', sample_output='1')
        ProblemTranslation.objects.create(problem=cls.problem, language='vi', name='Ví dụ',
                                          description='## Dữ liệu\n\n~a+b~', sample_output='Có')

    def setUp(self):
        cache.clear()

    def page(self, body, template='default'):
        page = FlatPage.objects.create(url='/%s/' % template, title='Reading', content=body,
                                       template_name='flatpages/%s.html' % template)
        page.sites.add(settings.SITE_ID)
        return page

    def test_math_and_plain_variants_share_navigation_and_keep_staff_links_outside_the_cache(self):
        for variant in ('markdown', 'markdown_math', 'default'):
            with self.subTest(template=variant):
                page = self.page('\n\n'.join('# Part %s\n\n~a+b~' % i for i in range(4)), variant)
                self.client.force_login(self.editor)
                editor = self.client.get(page.url, HTTP_ACCEPT_LANGUAGE='en')
                link = reverse('admin:flatpages_flatpage_change', args=[page.id])
                self.assertContains(editor, link)
                self.client.logout()
                public = self.client.get(page.url, HTTP_ACCEPT_LANGUAGE='en')
                self.assertNotContains(public, link)
                self.assertContains(public, 'class="article-index"')
                self.assertContains(public, 'href="#section-4"')
                self.assertEqual(b'data-math-library=' in public.content, variant != 'markdown')
                self.assertContains(public, 'data-samples data-wrap="Wrap lines"')
                self.assertNotContains(public, 'libs/select2/')

    def test_empty_flatpage_has_a_way_back(self):
        response = self.client.get(self.page('').url, HTTP_ACCEPT_LANGUAGE='en')
        self.assertContains(response, 'There is no content on this page yet.')
        self.assertContains(response, 'class="empty-state"')
        self.assertContains(response, 'class="button btn-secondary"')
        self.assertNotContains(response, 'class="article-index"')

    def test_optional_writing_guides_are_scoped_to_the_current_site(self):
        site = Site.objects.get_current()
        other = Site.objects.create(domain='other.example.org')
        path = '/about/comment/'
        self.client.force_login(self.editor)
        page = FlatPage.objects.create(url=path, title='Guide', content='Read before posting.')
        page.sites.add(other)
        self.assertNotContains(self.client.get(self.problem.get_absolute_url()), path)
        with self.assertNumQueries(1):
            self.assertFalse(has_guide(site, path))
        page.sites.add(site)
        self.assertContains(self.client.get(self.problem.get_absolute_url()), 'href="%s"' % path)
        page.content = ''
        page.save()
        self.assertFalse(has_guide(site, path))
        redirect = Redirect.objects.create(site=site, old_path=path, new_path=reverse('problem_list'))
        self.assertTrue(has_guide(site, path))
        redirect.new_path = ''
        redirect.save()
        self.assertFalse(has_guide(site, path))
        with self.assertNumQueries(0):
            self.assertTrue(has_guide(site, reverse('problem_list')))

    def test_nonstaff_content_permissions_do_not_offer_staff_links(self):
        editor = create_user('author', user_permissions=['change_flatpage', 'change_license'])
        self.client.force_login(editor)
        page = self.page('Content')
        self.assertNotContains(self.client.get(page.url), reverse('admin:flatpages_flatpage_change', args=[page.pk]))
        self.assertNotContains(self.client.get(self.license.get_absolute_url()),
                               reverse('admin:judge_license_change', args=[self.license.pk]))

    def test_licence_source_and_edit_permission(self):
        url = self.license.get_absolute_url()
        edit = reverse('admin:judge_license_change', args=[self.license.pk])
        public = self.client.get(url)
        self.assertContains(public, '<h2>Attribution</h2>')
        self.assertContains(public, 'href="https://example.org/terms"')
        self.assertNotContains(public, edit)
        self.client.force_login(self.editor)
        self.assertContains(self.client.get(url), edit)
        self.license.link = ''
        self.license.save()
        self.assertNotContains(self.client.get(url), 'href="https://example.org/terms"')

    def test_sample_link_and_columns_render_before_scripts_and_refresh_together(self):
        url = self.problem.get_absolute_url()

        def statement():
            page = self.client.get(url, HTTP_ACCEPT_LANGUAGE='en')
            self.assertNotContains(page, 'statement-samples.js')
            return fromstring(page.content.decode())

        fields = statement()
        self.assertEqual(fields.xpath('//a[@data-jump-samples]/@href'), ['#sample-fields-demo'])
        self.assertEqual(fields.xpath('//div[@class="sample-pair"]//code/text()'), ['2 < 3', '1'])
        self.problem.sample_input = self.problem.sample_output = ''
        self.problem.description = '# Sample input\n\n    42\n\n# Sample output\n\n    1'
        self.problem.save()
        for _ in range(2):
            body = statement()
            self.assertEqual(body.xpath('//a[@data-jump-samples]/@href'), ['#examples-demo'])
            self.assertEqual(body.xpath('//div[@class="sample-pair"]//h2[@tabindex="-1"]/@id'), ['examples-demo'])
        self.problem.description = '# Input\n\n    3'
        self.problem.save()
        self.assertFalse(statement().xpath('//*[@data-jump-samples]'))

        translated = self.problem.translations.get(language='vi')
        self.assertContains(self.client.get(url, HTTP_ACCEPT_LANGUAGE='vi'), '#sample-fields-demo')
        translated.sample_output = ''
        translated.description = '# Đầu vào mẫu\n\n    3'
        translated.save()
        self.assertContains(self.client.get(url, HTTP_ACCEPT_LANGUAGE='vi'), '#examples-demo')
        self.assertFalse(statement().xpath('//*[@data-jump-samples]'))

    def test_sample_data_is_literal_in_the_statement_and_print_view(self):
        data = '  12\t7\n\t[user:reader] [ruser:reader]\n$x$ ~y~\n   \n<3 & 4>\n\n'
        self.problem.description = (
            '[user:reader] $x$\n\n# Sample input\n\n```\n' + data + '```\n\n'
            '# Sample output\n\n    2\t3\n    $x$ [user:reader]\n'
        ).replace('\n', '\r\n')
        self.problem.sample_input = '\t<abc> [user:reader]\r\n'
        self.problem.sample_output = ' & \n'
        self.problem.save()
        for view in ('problem_detail', 'problem_raw'):
            with self.subTest(view=view):
                page = self.client.get(reverse(view, args=['demo']), HTTP_ACCEPT_LANGUAGE='en')
                doc = fromstring(page.content.decode())
                self.assertTrue(doc.xpath('//p//a[text()="reader"]'))
                self.assertEqual(doc.xpath('//pre/code/text()'),
                                 [data, '2\t3\n$x$ [user:reader]\n', '\t<abc> [user:reader]\n', ' & \n'])
                self.assertFalse(doc.xpath('//pre//a|//pre//abc'))

    def test_highlighted_fences_are_reachable_and_retain_their_tokens(self):
        self.problem.description = (
            '## Example\n\n### Input\n\n```text\n\t1\t2\n```\n\n'
            '### Output\n\n```cpp\nint answer = 3;\n```\n'
        )
        self.problem.sample_input = self.problem.sample_output = ''
        self.problem.save()
        page = self.client.get(self.problem.get_absolute_url(), HTTP_ACCEPT_LANGUAGE='en')
        doc = fromstring(page.content.decode())
        self.assertEqual(doc.xpath('//a[@data-jump-samples]/@href'), ['#examples-demo'])
        self.assertEqual(doc.xpath('//*[@data-sample="input"]/pre/code/text()'), ['\t1\t2\n'])
        self.assertTrue(doc.xpath('//*[@data-sample="output"]/pre/code/span'))

    def test_mentions_survive_before_and_after_literal_code(self):
        article = reference('<div>[user:reader] <code>[ruser:reader]</code> [user:reader]'
                            '<pre><code><b>[user:reader]</b></code> [user:reader]</pre> [ruser:reader]</div>')
        self.assertEqual(len(article.xpath('.//a')), 3)
        self.assertEqual(article.find('code').text, '[ruser:reader]')
        self.assertEqual(article.find('pre').text_content(), '[user:reader] [user:reader]')

    def test_author_markup_does_not_become_a_generated_example(self):
        self.problem.is_full_markup = True
        self.problem.description = (
            '<div class="sample-pair"><div data-sample="other"><pre>ordinary</pre></div></div>\n\n'
            '<div class="sample-pair"><div data-sample="input"><i tabindex="-1">note</i></div></div>\n\n'
            '# Sample output\n\n    42'
        )
        self.problem.sample_input = self.problem.sample_output = ''
        self.problem.save()
        body, jump = statement_body(self.problem, self.problem.description, 'tex', 'en', '', '', view='editor')
        doc = fromstring(body)
        self.assertEqual(doc.get_element_by_id(jump).text, 'Sample output')
        self.assertEqual(doc.xpath('//*[@data-sample="output"]/pre/code/text()'), ['42\n'])
        self.assertEqual(doc.xpath('//a[@data-return-solution]/@href'), ['#problem_submit'])
        self.assertFalse(doc.xpath('//*[@data-example]'))

    def test_each_view_refreshes_fields_on_translation_change_and_deletion(self):
        def check(expected):
            for view in ('problem', 'editor', 'booklet'):
                with self.subTest(view=view, expected=expected):
                    markup, jump = statement_body(self.problem, '', 'tex', 'vi', '1', expected, view=view)
                    doc = fromstring(markup)
                    self.assertEqual(doc.get_element_by_id(jump).get('tabindex'), '-1')
                    self.assertEqual(doc.xpath('//*[@data-sample="output"]//code/text()'), [expected])
                    self.assertEqual(bool(doc.xpath('//a[@data-return-solution]')), view == 'editor')

        translated = self.problem.translations.get(language='vi')
        check(translated.sample_output)
        translated.sample_output = 'Đã đổi'
        translated.save()
        check(translated.sample_output)
        translated.delete()
        check(self.problem.sample_output)
        self.problem.sample_output = '234'
        self.problem.save()
        check(self.problem.sample_output)

    def test_sample_links_include_fields_and_stay_out_of_print_and_other_views(self):
        self.problem.description = ('## Ví dụ\n\n### Ví dụ 1\n\n#### Input\n\n    1\n\n#### Output\n\n    4\n\n'
                                    '### Ví dụ 2\n\n#### Dữ liệu\n\n    2\n\n#### Kết quả\n\n    5')
        self.problem.save()
        self.problem.allowed_languages.add(Language.objects.get(key='CPP17'))
        judge = Judge.objects.create(name='active', online=True)
        judge.runtimes.add(Language.objects.get(key='CPP17'))
        judge.problems.add(self.problem)
        self.client.force_login(self.editor)

        def load_page(view):
            response = self.client.get(reverse(view, args=['demo']), HTTP_ACCEPT_LANGUAGE='en')
            self.assertEqual(response.status_code, 200)
            return fromstring(response.content.decode())

        for view in ('problem_detail', 'problem_submit', 'problem_detail'):
            doc = load_page(view)
            links = doc.xpath('//a[@data-jump-samples]/@href')
            self.assertEqual(links, ['#examples-demo'])
            anchors = doc.xpath('//div[@class="sample-pair"]//*[@tabindex="-1"]/@id')
            self.assertEqual(len(anchors), 3)
            self.assertEqual(anchors[-1], 'sample-fields-demo')
            self.assertEqual(doc.xpath('//*[@class="sample-navigation"]/a[@href!="#problem_submit"]/@href'),
                             ['#' + anchors[index] for index in (1, 0, 2, 1)])
            self.assertEqual(len(doc.xpath('//a[@data-return-solution]')), 3 if view == 'problem_submit' else 0)
            self.assertEqual(doc.xpath('//*[@data-sample]/@data-sample'), ['input', 'output'] * 3)
            self.assertEqual(doc.xpath('//*[@data-sample]//pre/code/text()'),
                             ['1\n', '4\n', '2\n', '5\n', '2 < 3', '1'])
        handout = load_page('problem_raw')
        self.assertFalse(handout.xpath('//a[@data-jump-samples or @data-return-solution]'))
        self.assertFalse(handout.xpath('//*[@class="sample-navigation"]'))
        self.assertEqual(handout.xpath('//pre/code/text()'), ['1\n', '4\n', '2\n', '5\n', '2 < 3', '1'])

    def test_statement_and_print_include_the_same_precise_limits(self):
        lang = Language.objects.get(key='CPP17')
        self.problem.allowed_languages.add(lang)
        self.problem.language_limits.create(language=lang, time_limit=1.0125, memory_limit=130176)
        for name in ('problem_detail', 'problem_raw'):
            page = self.client.get(reverse(name, args=['demo']), HTTP_ACCEPT_LANGUAGE='en')
            doc = fromstring(page.content)
            for value in ['1 s', '1.0125 s', '64 MB', '127.125 MB']:
                self.assertIn(value, doc.text_content())
            self.assertTrue(doc.xpath('//span[@title="130176 KiB"]'))

    def test_editorial_actions_match_judge_availability_and_the_readers_own_history(self):
        path = create_solution(self.problem, authors=[self.editor.username], content='Hint').get_absolute_url()
        submit = reverse('problem_submit', args=['demo'])
        history = reverse('user_submissions', args=['demo', self.editor.username])

        def links():
            doc = fromstring(self.client.get(path).content)
            self.assertEqual(doc.xpath('//h1/a/@href'), [self.problem.get_absolute_url()])
            self.assertEqual(len(doc.xpath('//article//a[@href=$url]', url=self.problem.get_absolute_url())), 0)
            return doc.xpath('//footer[contains(@class, "editorial-actions")]/a/@href')

        self.assertEqual(links(), [reverse('status_all')])
        judge = Judge.objects.create(name='editorial', online=True)
        lang = Language.objects.get(key='CPP17')
        self.problem.allowed_languages.add(lang)
        judge.problems.add(self.problem)
        judge.runtimes.add(lang)
        Submission.objects.create(user=self.editor.profile, problem=self.problem, language=lang)
        self.assertEqual(links(), [reverse('auth_login') + '?next=' + submit])
        self.client.force_login(create_user('newcomer'))
        self.assertEqual(links(), [submit])
        self.client.force_login(self.editor)
        self.assertEqual(links(), [submit, history])
        judge.runtimes.clear()
        self.assertEqual(links(), [reverse('status_all'), history])

    def test_print_statement_uses_the_same_samples_and_source_as_problem(self):
        with patch('judge.views.problem.PDF_RENDERING_ENABLED', False):
            detail = self.client.get(reverse('problem_detail', args=['demo']))
        self.assertContains(detail, 'href="%s"' % reverse('problem_raw', args=['demo']))
        self.assertNotContains(detail, '<iframe name="raw_problem"')
        page = self.client.get(reverse('problem_raw', args=['demo']), HTTP_ACCEPT_LANGUAGE='en')
        self.assertContains(page, '<title>Example · demo</title>')
        self.assertContains(page, 'href="http://testserver/about/"')
        self.assertContains(page, 'href="http://testserver/license/simple"')
        self.assertContains(page, 'math-loaded')
        self.assertContains(page, '<h2>Input</h2>')
        self.assertContains(page, '<code>2 &lt; 3</code>')
        self.assertContains(page, 'id="print-handout"')
        private = create_problem('private', is_public=False, sample_input='not public')
        response = self.client.get(reverse('problem_raw', args=[private.code]))
        self.assertNotContains(response, private.sample_input, status_code=404)

    @patch('judge.views.problem.PDF_RENDERING_ENABLED', True)
    @patch('judge.utils.pdfoid.render_pdf')
    def test_original_pdf_takes_precedence_over_a_cached_version_in_the_requested_language(self, render):
        self.problem.pdf_url = 'https://example.org/original.pdf'
        self.problem.save(update_fields=['pdf_url'])
        self.problem.translations.filter(language='vi').update(description=' ')
        with TemporaryDirectory() as directory, self.settings(DMOJ_PDF_PROBLEM_CACHE=directory):
            Path(directory, 'demo.vi.pdf').write_bytes(b'old cached statement')
            page = self.client.get(reverse('problem_pdf', args=['demo', 'vi']), HTTP_ACCEPT_LANGUAGE='en')
            self.assertContains(page, 'href="https://example.org/original.pdf"')
            self.assertContains(page, 'Ví dụ')
            self.assertNotContains(page, 'old cached statement')
            self.assertNotContains(page, 'id="print-handout"')
        render.assert_not_called()

    @override_settings(DMOJ_PDF_PROBLEM_CACHE=None)
    @patch('judge.views.problem.PDF_RENDERING_ENABLED', True)
    @patch('judge.utils.pdfoid.render_pdf')
    def test_pdf_only_uses_original_instead_of_printing_a_link(self, render):
        task = create_problem('handout', is_public=True, description=' ', pdf_url='https://example.org/task.pdf')
        for name in ('problem_detail', 'problem_raw', 'problem_pdf'):
            page = self.client.get(reverse(name, args=[task.code]), HTTP_ACCEPT_LANGUAGE='en')
            self.assertContains(page, 'href="https://example.org/task.pdf"')
            self.assertNotContains(page, 'id="pdf_button"')
            self.assertNotContains(page, 'id="print-handout"')
        task.pdf_url = '/pdf/missing-qa-asset.pdf'
        task.save(update_fields=['pdf_url'])
        for name in ('problem_detail', 'problem_raw'):
            page = self.client.get(reverse(name, args=[task.code]), HTTP_ACCEPT_LANGUAGE='en')
            self.assertContains(page, 'The PDF statement is unavailable.')
            self.assertNotContains(page, task.pdf_url)
        render.assert_not_called()

    @override_settings(DMOJ_PDF_PROBLEM_CACHE=None)
    @patch('judge.views.problem.PDF_RENDERING_ENABLED', True)
    @patch('judge.utils.pdfoid.render_pdf', side_effect=RuntimeError('internal diagnostic'))
    def test_unavailable_renderer_offers_localized_handout_and_keeps_access_rules(self, render):
        page = self.client.get(reverse('problem_pdf', args=['demo', 'vi']), HTTP_ACCEPT_LANGUAGE='en')
        self.assertContains(page, 'PDF generation failed.')
        self.assertIn('no-store', page['Cache-Control'])
        self.assertContains(page, 'Ví dụ')
        self.assertContains(page, 'id="print-handout"')
        self.assertNotContains(page, 'internal diagnostic')
        private = create_problem('offline', is_public=False, description='hidden')
        denied = self.client.get(reverse('problem_pdf', args=[private.code]))
        self.assertNotContains(denied, 'id="print-handout"', status_code=404)
        render.assert_called_once()

    @override_settings(LANGUAGE_CODE='en')
    @patch('judge.utils.pdfoid.render_pdf', return_value=b'pdf')
    def test_pdf_uses_localized_statement_with_sample_fallback_without_screen_actions(self, render):
        self.assertEqual(render_statement_pdf(self.problem, 'vi', 'https://example.org/problem/demo/pdf'), b'pdf')
        self.assertEqual(render.call_args.kwargs['title'], 'Ví dụ')
        doc = fromstring(render.call_args.kwargs['html'])
        self.assertEqual(doc.get('lang'), 'vi')
        self.assertEqual(doc.xpath('//h1/text()'), ['Ví dụ'])
        self.assertIn('a+b', doc.text_content())
        self.assertEqual(doc.xpath('//pre/code/text()'), ['2 < 3', 'Có'])
        self.assertFalse(doc.xpath('//button'))
        self.assertIn('https://example.org/static/martor-mathjax.js', doc.xpath('//script/@src'))
