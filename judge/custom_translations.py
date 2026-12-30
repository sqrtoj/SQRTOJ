from django.utils.translation import gettext as _
from django.utils.translation import ngettext

# You can put messages that you want to translate here
# Check this link for more information
# https://stackoverflow.com/questions/7878028/override-default-django-translations/20439571#20439571


# Translate Password validation
ngettext(
    'This password is too short. It must contain at least %(min_length)d character.',
    'This password is too short. It must contain at least %(min_length)d characters.',
    1,
)
ngettext(
    'Your password must contain at least %(min_length)d character.',
    'Your password must contain at least %(min_length)d characters.',
    1,
)
_('The password is too similar to the %(verbose_name)s.')
_('Your password can’t be too similar to your other personal information.')
_('This password is entirely numeric.')
_('Your password can’t be entirely numeric.')

# NavBar
_('Problems')
_('posted {time}')

# Numeric fields
_('Enter a whole number.')
_('Ensure this value is greater than or equal to %(limit_value)s.')
_('Ensure this value is less than or equal to %(limit_value)s.')

# Comment
_('commented {time}')

# Contest duration
_('%(duration)s long')
_('%(time_limit)s to solve after joining')
