import '../.config/blueprint/modules/frontend.just'

# Regenerate the owner API client, types and validators from contract/openapi.json.
[group('generation')]
gen:
    pnpm run gen
