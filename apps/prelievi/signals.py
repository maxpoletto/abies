"""Preserve harvest allocations before replacement or cascading deletion."""

from decimal import Decimal

from django.db.models.signals import pre_delete
from django.dispatch import receiver
from simple_history.signals import pre_create_historical_record

from apps.prelievi.models import Harvest, HarvestSpecies, HarvestTractor, harvest_shares


def _current_shares(instance, using, *, species=None):
    if species is None:
        species = HarvestSpecies.objects.using(using).filter(harvest_id=instance.pk).select_related('species')
    tractors = HarvestTractor.objects.using(using).filter(harvest_id=instance.pk).select_related('tractor')
    return harvest_shares(((part.species, part.percent) for part in species),
                          ((part.tractor, part.percent) for part in tractors))


@receiver(pre_delete, sender=Harvest)
def capture_deleted_species_masses(sender, instance, using, **kwargs):
    # simple-history records deletion in post_delete, after child rows are gone.
    # Freeze names as well as IDs: later renames must not rewrite this record.
    breakdown = HarvestSpecies.objects.using(using).filter(
        harvest_id=instance.pk,
    ).select_related('species').order_by(
        'species__sort_order', 'species__common_name', 'species_id',
    )
    snapshot = []
    for part in breakdown:
        mass = Decimal(instance.mass_q) * part.percent / Decimal(100)
        if mass != 0:
            snapshot.append({
                'species_id': part.species_id,
                'species_name': part.species.common_name,
                'mass_q': str(mass),
            })
    instance._audit_species_masses = snapshot
    instance._audit_shares = _current_shares(instance, using, species=breakdown)


@receiver(pre_create_historical_record, sender=Harvest.history.model)
def attach_allocations(sender, instance, history_instance, using, **kwargs):
    context = history_instance.audit_context
    shares = getattr(instance, '_audit_shares', None)
    if history_instance.history_type == '~':
        previous = _current_shares(instance, using)
        if shares is None:
            shares = previous
        elif previous != shares:
            # Include the actual old junctions even on the first edit of
            # a harvest that has no allocation snapshot in its history.
            context['previous_shares'] = previous
    if shares is not None:
        context['shares'] = shares
    if history_instance.history_type == '-':
        history_instance.species_masses = instance._audit_species_masses
