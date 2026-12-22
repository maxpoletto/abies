"""Event-time labels shared by Abies history tables and explicit batch writes."""
from functools import cache

from django.db import models
from django.db.models.signals import pre_delete, pre_save
from django.dispatch import receiver
from simple_history.models import HistoricalRecords
from simple_history.signals import post_create_historical_record, pre_create_historical_record

from config.constants import DIGEST_AUDIT_RECENT, FIELD_ARCHIVED


class HistoryContext(models.Model):
    # Null on older history. Only readable references and operation metadata
    # belong here. Never copy model dictionaries, requests or credentials.
    audit_context = models.JSONField(null=True, blank=True)

    class Meta:
        abstract = True


def audit_history(*, bases=(), **kwargs):
    return HistoricalRecords(bases=[HistoryContext, *bases], **kwargs)


def public_username(username, pk):
    # OAuth stores the email address as its username. All readers see Controllo.
    return f'#{pk}' if '@' in username else username


def reference_label(obj):
    if obj._meta.label_lower == 'base.harvestdetail' and obj.interval is not None:
        return str(obj.interval)
    if obj._meta.label_lower == 'base.user':
        return obj.get_full_name().strip() or public_username(obj.username, obj.pk)
    if obj._meta.label_lower == 'base.hypsoparamset':
        return f'#{obj.pk}'
    return str(obj)


@cache
def reference_fields(model):
    from apps.base.audit import audit_configs

    fields = next(fields for cls, _, fields in audit_configs() if cls is model)
    return {field.attname: field for field in model._meta.fields
            if isinstance(field, models.ForeignKey) and field.attname in fields}


def target_model(target_type):
    from apps.base.models import HarvestPlanItem, Survey
    from apps.ipso.models import IpsoUploadTargetType

    return {
        IpsoUploadTargetType.HARVEST_PLAN_ITEM: HarvestPlanItem,
        IpsoUploadTargetType.SURVEY: Survey,
    }.get(target_type)


def reference_objects(model):
    """Fetch all levels used by readable parcel and intervention names."""
    query = model.objects
    if model._meta.label_lower == 'base.harvestplanitem':
        return query.select_related('harvest_plan', 'parcel__region', 'region')
    if model._meta.label_lower == 'base.parcel':
        return query.select_related('region')
    if model._meta.label_lower == 'base.user':
        return query.only('first_name', 'last_name', 'username')
    return query


def event_context(instance, user):
    context = {}
    if user is not None:
        context['actor'] = {'id': user.pk, 'label': reference_label(user)}
    refs = {}
    for name, field in reference_fields(type(instance)).items():
        pk = getattr(instance, name)
        if pk is None:
            continue
        if field.is_cached(instance):
            obj = getattr(instance, field.name)
        else:
            obj = reference_objects(field.related_model).filter(pk=pk).first()
        if obj is not None:
            refs[name] = reference_label(obj)
    if instance._meta.label_lower == 'ipso.ipsoupload' and instance.target_id is not None:
        target = target_model(instance.target_type)
        if target:
            obj = reference_objects(target).filter(pk=instance.target_id).first()
            if obj is not None:
                refs['target_id'] = reference_label(obj)
    if instance._meta.label_lower == 'base.hypsoparamset':
        context['surveys'] = list(instance.surveys.order_by('pk').values('id', 'name'))
    if refs:
        context['refs'] = refs
    return context


def record_operation(parent, user, context, *, created=False, **details):
    """Record a complete operation once the parent and children are in place."""
    if user is None:
        user = parent.history.model.get_default_history_user(parent)
    parent.history.bulk_history_create(
        [parent], update=not created, default_user=user,
        custom_historical_attrs={'audit_context': {**event_context(parent, user), **context}, **details},
    )
    # bulk_history_create bypasses both simple-history signals.
    _invalidate(parent._state.db)


@receiver(pre_save, sender='base.Observation')
@receiver(pre_delete, sender='base.Observation')
def capture_observation(sender, instance, using, signal, update_fields=None, **kwargs):
    if signal is pre_save and FIELD_ARCHIVED not in (update_fields or ()):
        return
    instance._audit_observation = {
        'categories': list(instance.categories.using(using).order_by('pk').values('id', 'name')),
        'photos': list(instance.photos.using(using).order_by('pk').values(
            'id', 'checksum', 'content_type', 'size_bytes')),
    }


@receiver(pre_create_historical_record)
def freeze_context(sender, instance, history_instance, history_user, **kwargs):
    if isinstance(history_instance, HistoryContext):
        history_instance.audit_context = event_context(instance, history_user)
        if instance._meta.label_lower == 'base.user':
            history_instance.password_changed = getattr(instance, '_audit_password_changed', False)
        if instance._meta.label_lower == 'base.satellitecredentials':
            history_instance.audit_context['configured'] = bool(instance.encrypted_secret)
        if hasattr(instance, '_audit_observation'):
            history_instance.audit_context['observation'] = instance._audit_observation
            del instance._audit_observation


@receiver(post_create_historical_record)
def invalidate_history(sender, history_instance, using, **kwargs):
    """Include CLI, cascade and Ipso writes in the enclosing transaction."""
    if isinstance(history_instance, HistoryContext):
        _invalidate(using)


def _invalidate(using):
    from apps.base.models import DigestStatus

    # An in-flight builder already has a status row and observes every
    # later dirty mark. There is no file to invalidate before first use.
    DigestStatus.objects.using(using).filter(name__in=('audit', DIGEST_AUDIT_RECENT)).update(
        stale=True, dirty_seq=models.F('dirty_seq') + 1,
    )
