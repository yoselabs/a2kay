## ADDED Requirements

### Requirement: Project and Research allow Signal and PurchaseList children

The kernel `project` and `research` types SHALL each gain `allowed_relations` entries `{name: "signal", type: "signal", cardinality: "0..n"}` and `{name: "purchase_list", type: "purchase_list", cardinality: "0..n"}`, in addition to their existing `decision` and `artifact` relations. The `k` pack's overriding `project.yml`/`research.yml` (which fully replace the kernel files for the `{id}-{slug}` numbering convention) SHALL carry the same two additions, so vaults running the `k` pack gain the relations too — a same-named ontology file in a derived pack replaces the base pack's file wholesale rather than merging, so the kernel-only addition would not otherwise propagate.

#### Scenario: Kernel research accepts a signal child

- **GIVEN** a kernel-only vault with research R121
- **WHEN** `entity.create(type="signal", parent="R121", slug="example")` is called
- **THEN** the signal is created without a `required_relation`/composition violation

#### Scenario: K-pack project accepts a purchase_list child

- **GIVEN** a vault initialized with the `k` pack, with project P148
- **WHEN** `entity.create(type="purchase_list", parent="P148", slug="example")` is called
- **THEN** the purchase list is created without a composition violation

### Requirement: Kernel pack manifest lists the new kinds

The kernel `pack.yml` `kinds:` list SHALL include `signal` and `purchase_list`. Neither requires its own entry in the `k` pack's `kinds:` list, since `k` does not override either kind's ontology file and inherits both via the `extends: kernel` chain.

#### Scenario: k-pack vault has signal and purchase_list available

- **GIVEN** a vault initialized with the `k` pack
- **WHEN** the ontology is loaded
- **THEN** `signal` and `purchase_list` are both registered kinds, using the kernel's unmodified `signal.yml`/`purchase_list.yml`
