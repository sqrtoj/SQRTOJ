import errno
import os
from typing import Optional

from django.conf import settings
from django.contrib.flatpages.models import FlatPage
from django.core.cache import cache
from django.core.cache.utils import make_template_fragment_key
from django.db import transaction
from django.db.models.signals import m2m_changed, post_delete, post_save
from django.dispatch import receiver
from registration.models import RegistrationProfile
from registration.signals import user_registered

from judge.caching import STATEMENT_FRAGMENTS, finished_submission
from judge.models import BlogPost, Comment, Contest, ContestAnnouncement, ContestParticipation, ContestSubmission, \
    EFFECTIVE_MATH_ENGINES, Judge, Language, License, MiscConfig, Organization, Problem, ProblemTranslation, Profile, \
    Submission, WebAuthnCredential
from judge.tasks import on_new_comment
from judge.views.register import RegistrationView


def get_pdf_path(basename: str) -> Optional[str]:
    if not settings.DMOJ_PDF_PROBLEM_CACHE:
        return None

    return os.path.join(settings.DMOJ_PDF_PROBLEM_CACHE, basename)


def unlink_if_exists(file):
    try:
        os.unlink(file)
    except OSError as e:
        if e.errno != errno.ENOENT:
            raise


def clear_markdown_cache(fragment, key, *, with_math=True):
    # Spoiler labels are localized even when the document itself isn't translated.
    variants = [(key, engine) for engine in EFFECTIVE_MATH_ENGINES] if with_math else [(key,)]
    cache.delete_many([make_template_fragment_key(fragment, variant + (language,))
                       for variant in variants for language, _ in settings.LANGUAGES])


def clear_statement_cache(problem_id, languages):
    cache.delete_many([
        make_template_fragment_key(fragment, (problem_id, engine, language))
        for language in languages for fragment in STATEMENT_FRAGMENTS.values() for engine in EFFECTIVE_MATH_ENGINES
    ])


def clear_problem_cache(problem_id, problem_code):
    cache.delete_many([
        make_template_fragment_key('submission_problem', (problem_id,)),
        make_template_fragment_key('problem_feed', (problem_id,)),
        'problem_tls:%s' % problem_id, 'problem_mls:%s' % problem_id,
    ])
    clear_statement_cache(problem_id, (lang for lang, _ in settings.LANGUAGES))
    cache.delete_many([make_template_fragment_key('problem_authors', (problem_id, lang))
                       for lang, _ in settings.LANGUAGES])
    cache.delete_many(['generated-meta-problem:%s:%d' % (lang, problem_id) for lang, _ in settings.LANGUAGES])

    for lang, _ in settings.LANGUAGES:
        cached_pdf_filename = get_pdf_path('%s.%s.pdf' % (problem_code, lang))
        if cached_pdf_filename is not None:
            unlink_if_exists(cached_pdf_filename)


@receiver(post_save, sender=Problem)
def problem_update(sender, instance, **kwargs):
    if hasattr(instance, '_updating_stats_only'):
        return

    clear_problem_cache(instance.id, instance.code)


def _invalidate_problem_translation_cache(instance):
    clear_statement_cache(instance.problem_id, (instance.language,))
    cache.delete('generated-meta-problem:%s:%d' % (instance.language, instance.problem_id))
    try:
        problem_code = instance.problem.code
    except Problem.DoesNotExist:
        return
    cached_pdf_filename = get_pdf_path('%s.%s.pdf' % (problem_code, instance.language))
    if cached_pdf_filename is not None:
        unlink_if_exists(cached_pdf_filename)


@receiver(post_save, sender=ProblemTranslation)
def problem_translation_update(sender, instance, **kwargs):
    _invalidate_problem_translation_cache(instance)


@receiver(post_delete, sender=ProblemTranslation)
def problem_translation_delete(sender, instance, **kwargs):
    _invalidate_problem_translation_cache(instance)


@receiver(post_save, sender=Profile)
def profile_update(sender, instance, **kwargs):
    if hasattr(instance, '_updating_stats_only'):
        return

    clear_markdown_cache('user_about', instance.id)


@receiver(post_delete, sender=WebAuthnCredential)
def webauthn_delete(sender, instance, **kwargs):
    try:
        profile = instance.user
    except Profile.DoesNotExist:
        return
    if profile.webauthn_credentials.count() == 0:
        profile.is_webauthn_enabled = False
        profile.save(update_fields=['is_webauthn_enabled'])


@receiver(post_save, sender=Contest)
def contest_update(sender, instance, **kwargs):
    if hasattr(instance, '_updating_stats_only'):
        return

    cache.delete('generated-meta-contest:%d' % instance.id)
    clear_markdown_cache('contest_html', instance.id)


@receiver(post_save, sender=License)
def license_update(sender, instance, **kwargs):
    clear_markdown_cache('license_html', instance.id, with_math=False)


@receiver(post_save, sender=Language)
def language_update(sender, instance, **kwargs):
    clear_markdown_cache('language_html', instance.id, with_math=False)
    cache.delete('lang:cn_map')


@receiver(post_save, sender=Judge)
def judge_update(sender, instance, **kwargs):
    cache.delete(make_template_fragment_key('judge_html', (instance.id,)))


@receiver(post_save, sender=Comment)
def comment_update(sender, instance, created, **kwargs):
    cache.delete('comment_feed:%d' % instance.id)
    if not created:
        return
    on_new_comment.delay(instance.id)


@receiver(post_save, sender=BlogPost)
def post_update(sender, instance, **kwargs):
    cache.delete_many([
        'blog_slug:%d' % instance.id,
        'blog_feed:%d' % instance.id,
    ])
    clear_markdown_cache('post_summary', instance.id, with_math=False)
    clear_markdown_cache('post_content', instance.id)


@receiver(post_delete, sender=Submission)
def submission_delete(sender, instance, **kwargs):
    finished_submission(instance)
    try:
        profile = instance.user
    except Profile.DoesNotExist:
        pass
    else:
        profile._updating_stats_only = True
        profile.calculate_points()
    try:
        problem = instance.problem
    except Problem.DoesNotExist:
        pass
    else:
        problem._updating_stats_only = True
        problem.update_stats()


@receiver(post_delete, sender=ContestSubmission)
def contest_submission_delete(sender, instance, **kwargs):
    try:
        participation = instance.participation
    except ContestParticipation.DoesNotExist:
        pass
    else:
        participation.recompute_results()
    Submission.objects.filter(id=instance.submission_id).update(contest_object=None)


@receiver(post_save, sender=Organization)
def organization_update(sender, instance, **kwargs):
    clear_markdown_cache('organization_html', instance.id)


@receiver(m2m_changed, sender=Organization.admins.through)
def organization_admin_update(sender, instance, action, **kwargs):
    if action == 'post_add':
        pks = kwargs.get('pk_set') or set()
        for profile in Profile.objects.filter(pk__in=pks):
            profile.organizations.add(instance)


@receiver(post_save, sender=MiscConfig)
def misc_config_update(sender, instance, **kwargs):
    cache.delete('misc_config')


@receiver(post_delete, sender=MiscConfig)
def misc_config_delete(sender, instance, **kwargs):
    cache.delete('misc_config')


@receiver(post_save, sender=ContestSubmission)
def contest_submission_update(sender, instance, **kwargs):
    Submission.objects.filter(id=instance.submission_id).update(contest_object_id=instance.participation.contest_id)


@receiver(post_save, sender=FlatPage)
def flatpage_update(sender, instance, **kwargs):
    clear_markdown_cache('flatpage', instance.url, with_math=False)


@receiver(m2m_changed, sender=Profile.organizations.through)
def profile_organization_update(sender, instance, action, reverse, **kwargs):
    if reverse:
        if action in ('post_add', 'post_remove', 'post_clear'):
            instance.on_user_changes()
        return

    if action == 'pre_clear':
        instance._pre_clear_org_ids = list(instance.organizations.values_list('pk', flat=True))
    elif action == 'post_clear':
        org_ids = getattr(instance, '_pre_clear_org_ids', ())
        if hasattr(instance, '_pre_clear_org_ids'):
            delattr(instance, '_pre_clear_org_ids')
        for org in Organization.objects.filter(pk__in=org_ids):
            org.on_user_changes()
    elif action in ('post_remove', 'post_add'):
        pks = kwargs.get('pk_set') or set()
        for org in Organization.objects.filter(pk__in=pks):
            org.on_user_changes()


@receiver(post_save, sender=ContestAnnouncement)
def contest_announcement_create(sender, instance, created, **kwargs):
    if not created:
        return

    instance.send()


@receiver(user_registered, sender=RegistrationView)
def registration_user_registered(sender, user, request, **kwargs):
    """Automatically activate user if SEND_ACTIVATION_EMAIL is False"""

    if not getattr(settings, 'SEND_ACTIVATION_EMAIL', True):
        # get should never fail here
        # but if it does, we won't catch it so it can show up in our log
        profile = RegistrationProfile.objects.get(user=user)

        user.is_active = True
        profile.activated = True

        with transaction.atomic():
            user.save()
            profile.save()
