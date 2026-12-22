"""Shared fields and cache invalidation for Abies history tables."""
from django.db import models
from django.dispatch import receiver
from simple_history.models import HistoricalRecords
from simple_history.signals import post_create_historical_record


class HistoryContext(models.Model):
    # Null on older history. Only readable references and operation metadata
    # belong here. Never copy model dictionaries, requests or credentials.
    audit_context = models.JSONField(null=True, blank=True)

    class Meta:
        abstract = True


def audit_history(*, bases=(), **kwargs):
    return HistoricalRecords(bases=[HistoryContext, *bases], **kwargs)


@receiver(post_create_historical_record)
def invalidate_history(sender, history_instance, using, **kwargs):
    """Include CLI, cascade and Ipso writes in the enclosing transaction."""
    if isinstance(history_instance, HistoryContext):
        _invalidate(using)


def _invalidate(using):
    from apps.base.models import DigestStatus

    # An in-flight builder already has a status row and observes every
    # later dirty mark. There is no file to invalidate before first use.
    DigestStatus.objects.using(using).filter(name='audit').update(
        stale=True, dirty_seq=models.F('dirty_seq') + 1,
    )
