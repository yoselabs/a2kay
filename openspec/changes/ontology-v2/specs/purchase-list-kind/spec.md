## REMOVED Requirements

### Requirement: Purchase list type nested under Project or Research
**Reason**: A purchase list is a register of purchase items (ontology-v2 D8).
**Migration**: The conversion creates a register with `item_kind: purchase`; each line item becomes a register_item.

### Requirement: Purchase list fields and line items as statements
**Reason**: Same as above; `statement` is removed.
**Migration**: Same as above.
