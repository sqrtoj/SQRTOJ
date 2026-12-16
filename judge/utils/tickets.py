import logging

from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Q
from kombu.exceptions import OperationalError

from judge import event_poster as event
from judge.models import Problem, Ticket, TicketMessage
from judge.tasks import on_new_ticket


def own_ticket_filter(profile_id):
    return Q(assignees__id=profile_id) | Q(user_id=profile_id)


def filter_visible_tickets(queryset, user):
    return queryset.filter(own_ticket_filter(user.profile.id) |
                           Q(content_type=ContentType.objects.get_for_model(Problem),
                             object_id__in=Problem.get_editable_problems(user))).distinct()


@transaction.atomic
def create_ticket(user, linked_item, title, body, assignees=()):
    if linked_item.pk is None:
        linked_item.save()
    ticket = Ticket.objects.create(user=user, linked_item=linked_item, title=title)
    message = TicketMessage.objects.create(ticket=ticket, user=user, body=body)
    ticket.assignees.set(assignees)

    if event.real:
        payload = {
            'type': 'new-ticket', 'id': ticket.pk, 'message': message.pk, 'user': user.pk,
            'assignees': list(ticket.assignees.values_list('pk', flat=True)),
        }
        transaction.on_commit(lambda: event.post('tickets', payload))

    enqueue_ticket_webhook(on_new_ticket, ticket.pk, ticket.content_type_id, ticket.object_id, body)
    return ticket


def enqueue_ticket_webhook(task, *args):
    def enqueue():
        try:
            task.delay(*args)
        except (OperationalError, OSError):
            logging.getLogger(__name__).exception('Could not enqueue %s for record %s', task.name, args[0])

    transaction.on_commit(enqueue)
