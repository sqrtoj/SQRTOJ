"""Keep the optional newsletter directory and signed-in confirmations navigable."""

from django.shortcuts import redirect
from django.urls import path
from django.views.decorators.http import require_http_methods
from newsletter import urls, views
from newsletter.models import Subscription


class SubscriptionReview(views.ActionTemplateView):
    template_name = 'newsletter/subscription_%(action)s_user.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        subscribed = Subscription.objects.filter(
            newsletter=self.newsletter, user=self.request.user, subscribed=True,
        ).exists()
        context['already_applied'] = subscribed == (self.action == 'subscribe')
        return context


def subscription_routes(view):
    action = view.action
    request_name = 'newsletter_%s_request' % action
    prefix = '<slug:newsletter_slug>/%s/' % action
    public = view.as_view()
    review = SubscriptionReview.as_view(action=action)
    confirm = view.as_view(confirm=True)

    @require_http_methods(['GET', 'HEAD', 'POST'])
    def request_action(request, newsletter_slug):
        if not request.user.is_authenticated:
            return public(request, newsletter_slug=newsletter_slug)
        # Reading the form should not create a subscription record.
        if request.method == 'POST':
            return redirect(request_name, newsletter_slug)
        return review(request, newsletter_slug=newsletter_slug)

    @require_http_methods(['GET', 'HEAD', 'POST'])
    def confirm_action(request, newsletter_slug):
        # The package also applies a change on GET. Bookmarks must only open the form.
        if request.method != 'POST' or not request.user.is_authenticated:
            return redirect(request_name, newsletter_slug)
        response = confirm(request, newsletter_slug=newsletter_slug)
        if response.status_code == 200:
            return redirect('newsletter_detail', newsletter_slug)
        return response

    return [
        path(prefix, request_action, name=request_name),
        path(prefix + 'confirm/', confirm_action, name='newsletter_%s_confirm' % action),
    ]


urlpatterns = [
    path('', views.NewsletterListView.as_view(allow_empty=True), name='newsletter_list'),
    *subscription_routes(views.SubscribeRequestView),
    *subscription_routes(views.UnsubscribeRequestView),
]
overrides = {route.name for route in urlpatterns}
urlpatterns.extend(route for route in urls.urlpatterns if route.name not in overrides)
