## MODIFIED Requirements

### Requirement: a2kay populates the MCP server-instructions connect-time pitch

a2kay SHALL populate the MCP server's advisory `instructions` field (a2kit's `mcp.instructions`, threaded into FastMCP) with a concise connect-time pitch that advises an agent to call `intro` first to learn the knowledge base's ontology, conventions, skills, and active context, and to report friction via `meta.feedback` when a verb or response is unhandy, confusing, or missing. The pitch SHALL be a fixed, deterministic value assembled at App-build time with no file I/O and no LLM call.

This nudge SHALL be best-effort and additive: it MUST NOT weaken the existing guarantee that discovery does not depend on `server.instructions` (an agent reaching `intro` through the flat tool catalog and its self-orienting description remains fully sufficient). The `meta.feedback` nudge is likewise best-effort: the verb remains discoverable and callable through the flat tool catalog and its own docstring without the pitch. The pitch SHALL be sourced from a fixed value internal to a2kay, NOT from `.a2kay/prompt.md` (which feeds the long-form `copilot` section of `intro`).

The environment SHALL win over a2kay's default: when `A2KIT_MCP__INSTRUCTIONS` is set, that value SHALL be used and a2kay SHALL NOT overwrite it; a2kay SHALL supply its default pitch only when the loaded configuration left `instructions` unset.

#### Scenario: the built app advertises the connect-time pitch by default

- **WHEN** the a2kay App is built without any `A2KIT_MCP__INSTRUCTIONS` environment override
- **THEN** the App's MCP configuration carries a non-empty `instructions` value
- **AND** that value advises the agent to call `intro` first
- **AND** that value advises the agent to report friction via `meta.feedback`

#### Scenario: an environment override wins over the default

- **GIVEN** `A2KIT_MCP__INSTRUCTIONS` is set in the environment to a custom value
- **WHEN** the a2kay App is built
- **THEN** the App's MCP `instructions` equals the environment value
- **AND** a2kay does not overwrite it with its default pitch

#### Scenario: the pitch is decoupled from prompt.md and from intro behavior

- **WHEN** the connect-time pitch is assembled
- **THEN** it does not read `.a2kay/prompt.md`
- **AND** the `intro` verb, the `copilot` section it serves, and `services/discovery.py` behave identically with or without the pitch populated

#### Scenario: discovery still works when a client ignores server.instructions

- **WHEN** an MCP client that does not surface `server.instructions` connects
- **THEN** `intro` is still listed in the flat tool catalog and callable
- **AND** `meta.feedback` is still listed in the flat tool catalog and callable
- **AND** orientation remains fully available through calling `intro`
