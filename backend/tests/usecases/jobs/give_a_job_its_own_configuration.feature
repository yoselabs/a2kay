@owner @spec:job-runtime
Feature: A job reads its own validated configuration
  A job that needs endpoints or keys declares `needs: ["config"]` and a settings class; its values live in a file of the
  machine's config home, never in the vault, and a missing or invalid one is an ask that names the field and the file.

  Background:
    Given a vault with no jobs

  @subprocess
  Scenario: A job reads its values from its file in the config home
    Given the owner puts the file ".a2kay/jobs/archive.py" in the vault containing:
      """
      from pydantic_settings import BaseSettings

      class Config(BaseSettings):
          bucket: str
          endpoint: str = "https://s3.example.invalid"

      __a2kay_job__ = {"name": "archive", "needs": ["config"]}
      __a2kay_config__ = Config

      def run(ctx):
          return {"bucket": ctx.config.bucket, "endpoint": ctx.config.endpoint}
      """
    And the owner puts the file "a2kay/jobs/archive.toml" in the config home containing:
      """
      bucket = "acme-archive"
      """
    And the owner runs "a2kay admin trust_vault"
    When the owner runs "a2kay admin run_job --name archive"
    Then the last run of "archive" field "status" is "success"
    And the last run of "archive" field "result.bucket" is "acme-archive"
    And the last run of "archive" field "result.endpoint" is "https://s3.example.invalid"

  @subprocess
  @bug:a2kay-qm52
  Scenario: A missing value names the field and file only in owner history
    Given the owner puts the file ".a2kay/jobs/archive.py" in the vault containing:
      """
      from pydantic_settings import BaseSettings

      class Config(BaseSettings):
          bucket: str

      __a2kay_job__ = {"name": "archive", "needs": ["config"]}
      __a2kay_config__ = Config

      def run(ctx):
          return {"bucket": ctx.config.bucket}
      """
    And the owner runs "a2kay admin trust_vault"
    When the owner runs "a2kay admin run_job --name archive"
    Then the last run of "archive" field "status" is "failed"
    And the last run of "archive" field "result.diagnostic.code" is "job_config_invalid"
    And the last run of "archive" field "result.traceback" contains "JobConfigError"
    When the agent calls "find" with:
      """
      {"type": "ask"}
      """
    Then the result field "items" has 1 item
    And the result field "notices" contains "job_config_invalid"
    And the result field "notices" does not contain "bucket"
    And the result field "notices" does not contain "archive.toml"
    When the owner runs "a2kay admin job_status --name archive"
    Then the output contains "bucket"
    And the output contains "archive.toml"

  @subprocess
  Scenario: A job that did not ask for configuration is refused it
    Given the owner puts the file ".a2kay/jobs/plain.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "plain"}

      def run(ctx):
          return {"bucket": ctx.config.bucket}
      """
    And the owner runs "a2kay admin trust_vault"
    When the owner runs "a2kay admin run_job --name plain"
    Then the last run of "plain" field "result.diagnostic.code" is "job_config_invalid"
