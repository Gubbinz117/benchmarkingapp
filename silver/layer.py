"""One person's view of silver.

Everyone shares the rows without an owner. When someone edits an indicator, they get
their own copy of its properties. If the edit affects ranks or changes, they also get
their own copy of its figures and averages. This picks the right rows for a person.
"""

from django.db.models import Q

from .models import Indicator, IndicatorAverage, IndicatorValue


def choose(model, user, own_codes):
    return model.objects.filter(
        Q(owner=user, code__in=own_codes) | Q(owner=None) & ~Q(code__in=own_codes)
    )


def indicators(user):
    own = Indicator.objects.filter(owner=user).order_by()
    return choose(Indicator, user, own.values("code"))


def _with_figures(model, user):
    own = Indicator.objects.filter(owner=user, own_figures=True).order_by()
    return choose(model, user, own.values("code"))


def values(user):
    return _with_figures(IndicatorValue, user)


def averages(user):
    return _with_figures(IndicatorAverage, user)
