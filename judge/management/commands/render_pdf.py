from django.conf import settings
from django.core.management.base import BaseCommand

from judge.models import Problem
from judge.utils.pdfoid import render_statement_pdf


class Command(BaseCommand):
    help = 'renders a PDF file of a problem'

    def add_arguments(self, parser):
        parser.add_argument('code', help='code of problem to render')
        parser.add_argument('-l', '--language', default=settings.LANGUAGE_CODE,
                            help='language to render PDF in')

    def handle(self, *args, **options):
        try:
            problem = Problem.objects.get(code=options['code'])
        except Problem.DoesNotExist:
            print('Bad problem code')
            return

        pdf = render_statement_pdf(problem, options['language'], settings.SITE_FULL_URL or '')
        with open(problem.code + '.pdf', 'wb') as output:
            output.write(pdf)
