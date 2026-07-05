# discovery-handshake

## ADDED Requirements

### Requirement: intro surfaces the available kinds with their when_to_use triggers

The `intro` verb SHALL surface the registered entity kinds as a routing menu: each kind's name paired with its `when_to_use` trigger. This is a prescriptive routing aid — it tells the agent *when* to reach for a kind — and deliberately does not carry per-kind field/schema detail (that stays behind the CLI `describe`). The menu reflects the currently registered kinds, so a vault that adds or overrides a kind sees it here.

#### Scenario: intro lists each kind with its trigger

- **WHEN** `intro` is invoked on a fresh instance
- **THEN** its output includes each of the 10 shipped kinds paired with that kind's `when_to_use` trigger
- **AND** it does not include per-kind field schemas
