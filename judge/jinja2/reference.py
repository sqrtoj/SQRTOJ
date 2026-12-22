import functools
import re
from collections import Counter, defaultdict
from urllib.parse import urljoin

from ansi2html import Ansi2HTMLConverter
from django.contrib.auth.models import AbstractUser
from django.contrib.flatpages.models import FlatPage
from django.contrib.redirects.models import Redirect
from django.templatetags.static import static
from django.urls import Resolver404, resolve, reverse
from django.utils.html import escape
from django.utils.safestring import mark_safe
from lxml.etree import iterwalk
from lxml.html import Element

from judge import lxml_tree
from judge.models import Contest, GeneralIssue, Problem, Profile
from judge.ratings import rating_class, rating_progress
from . import registry

rereference = re.compile(r'\[(r?user):(\w+)\]')


def get_user(username, data):
    if not data:
        element = Element('span', {'class': 'deleted-user'})
        element.text = username
        return element

    element = Element('span', {'class': Profile.get_user_css_class(*data)})
    link = Element('a', {'href': reverse('user_page', args=[username]), 'style': 'display: inline-block;'})
    link.text = username
    element.append(link)
    return element


def get_user_rating(username, data):
    if not data:
        element = Element('span')
        element.text = username
        return element

    rating = data[1]
    element = Element('a', {'class': 'rate-group', 'href': reverse('user_page', args=[username])})
    if rating:
        rating_css = rating_class(rating)
        rate_box = Element('span', {'class': 'rate-box ' + rating_css})
        rate_box.append(Element('span', {'style': 'height: %.3fem' % rating_progress(rating)}))
        element.append(rate_box)
    user = Element('span', {'class': Profile.get_user_css_class(*data)})
    user.text = username
    element.append(user)
    return element


def get_user_info(usernames):
    return {name: (rank, rating) for name, rank, rating in
            Profile.objects.filter(user__username__in=usernames)
                   .values_list('user__username', 'display_rank', 'rating')}


reference_map = {
    'user': (get_user, get_user_info),
    'ruser': (get_user_rating, get_user_info),
}


def process_reference(text):
    # text/tail -> text/tail + elements
    last = 0
    tail = text
    prev = None
    elements = []
    for piece in rereference.finditer(text):
        if prev is None:
            tail = text[last:piece.start()]
        else:
            prev.append(text[last:piece.start()])
        prev = list(piece.groups())
        elements.append(prev)
        last = piece.end()
    if prev is not None:
        prev.append(text[last:])
    return tail, elements


def populate_list(queries, list, element, tail, children):
    if children:
        for elem in children:
            queries[elem[0]].append(elem[1])
        list.append((element, tail, children))


def update_tree(list, results, is_tail=False):
    for element, text, children in list:
        after = []
        for type, name, tail in children:
            child = reference_map[type][0](name, results[type].get(name))
            child.tail = tail
            after.append(child)

        after = iter(reversed(after))
        if is_tail:
            element.tail = text
            link = element.getnext()
            if link is None:
                link = next(after)
                element.getparent().append(link)
        else:
            element.text = text
            link = next(after)
            element.insert(0, link)
        for child in after:
            link.addprevious(child)
            link = child


@registry.filter
def reference(text):
    tree = lxml_tree.fromstring(text)
    texts = []
    tails = []
    queries = defaultdict(list)
    walk = iterwalk(tree.tree, events=('start',))
    for _, element in walk:
        # A sample can literally contain [user:name]. Its following prose still supports mentions.
        if element.tag in ('pre', 'code'):
            walk.skip_subtree()
        elif element.text:
            populate_list(queries, texts, element, *process_reference(element.text))
        if element.tail:
            populate_list(queries, tails, element, *process_reference(element.tail))

    results = {type: reference_map[type][1](values) for type, values in queries.items()}
    update_tree(texts, results, is_tail=False)
    update_tree(tails, results, is_tail=True)
    return tree


@registry.function
def has_guide(site, path):
    """Only look up optional writing guides when their editor is rendered."""
    try:
        resolve(path)
    except Resolver404:
        pages = FlatPage.objects.filter(sites=site, url=path).exclude(content='').values('pk')
        redirects = Redirect.objects.filter(site=site, old_path=path).exclude(new_path='').values('pk')
        return pages.order_by().union(redirects.order_by()).exists()
    return True


@registry.filter
def indexed_article(content):
    """Add jump targets only for long, already-rendered reading pages."""
    article = lxml_tree.fromstring(content)
    headings = [(node, node.text_content().strip()) for node in article.xpath('./h2')]
    headings = [(node, title) for node, title in headings if title]
    if len(headings) < 4:
        return article, []
    ids = Counter(article.xpath('.//@id'))
    ids['article-title'] += 1
    sections = []
    for index, (node, title) in enumerate(headings, start=1):
        target = node.get('id')
        if not target or ids[target] != 1 or any(char.isspace() for char in target):
            if target:
                ids[target] -= 1
            target = 'section-%d' % index
            while target in ids:
                target += '-'
            ids[target] = 1
            node.set('id', target)
        node.set('tabindex', '-1')
        sections.append((target, title))
    return article, sections


@registry.filter
def item_title(item):
    if isinstance(item, Problem):
        return item.name
    elif isinstance(item, Contest):
        return item.name
    elif isinstance(item, GeneralIssue):
        return item.issue_url
    return '<Unknown>'


@registry.filter
def badge_image(url):
    # The original Admins badge predates fingerprinted assets and alternate site origins.
    if url == 'https://sqrtoj.edu.vn/static/icons/logo.svg':
        return static('icons/logo.svg')
    return url


@registry.function
def link_user(user):
    if isinstance(user, Profile):
        user, profile = user.user, user
    elif isinstance(user, AbstractUser):
        profile = user.profile
    elif type(user).__name__ == 'ContestRankingProfile':
        user, profile = user.user, user
    else:
        raise ValueError('Expected profile or user, got %s' % (type(user),))

    badge = profile.display_badge if isinstance(profile, Profile) else None
    if badge and badge.mini:
        name = escape(badge.name)
        display_badge_img = f'<img class="user-badge" src="{escape(badge_image(badge.mini))}" ' \
                            f'alt="{name}" title="{name}">'
    else:
        display_badge_img = ''

    return mark_safe(f'<span class="{escape(profile.css_class)}">'
                     f'<a class="user-link" href="{escape(reverse("user_page", args=[user.username]))}">'
                     f'{escape(profile.display_name)}</a>{display_badge_img}</span>')


@registry.function
@registry.render_with('user/link-list.html')
def link_users(users):
    return {'users': users}


@registry.function
@registry.render_with('runtime-version-fragment.html')
def runtime_versions(versions):
    return {'runtime_versions': versions}


@registry.filter(name='absolutify')
def absolute_links(text, url):
    tree = lxml_tree.fromstring(text)
    for anchor in tree.xpath('.//a'):
        href = anchor.get('href')
        if href:
            anchor.set('href', urljoin(url, href))
    return tree


@registry.function(name='urljoin')
def join(first, second, *rest):
    return functools.reduce(urljoin, (first, second, *rest))


@registry.filter(name='ansi2html')
def ansi2html(s):
    return mark_safe(Ansi2HTMLConverter(inline=False).convert(s, full=False))
