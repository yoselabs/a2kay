@scheduler @net @subprocess @spec:profile-regen @spec:distilled-overlay @spec:llm-adapter @spec:job-spoke
Feature: Regenerate the owner profile
  The shipped profile job distills an overlay from the owner's hand-written profile, what
  links to it and recent activity. It writes only the overlay. The model is a fake `claude`.

  Background:
    Given a vault with only the shipped job "profile-regen"
    And a fake "claude" on the path that exits 0
      """
      {"result": "Leads the harbor work from the ops team."}
      """
    And the owner runs "a2kay admin trust_vault"
    And the vault is served with its job runtime

  @bug:a2kay-d6n @known_bug:a2kay-azii
  Scenario: The job writes the overlay and leaves the hand-written profile alone
    Given a profile "Ada Quill" with id "me" and body:
      """
      Runs the ops team.
      """
    When the scheduler ticks
    Then the last run of "profile-regen" field "status" is "success"
    And the vault file "Profile/me.distilled.md" contains "Leads the harbor work from the ops team."
    When the agent reads "profile/me"
    Then the section text contains "Runs the ops team."
    And the section text does not contain "Leads the harbor work"

  @known_bug:a2kay-azii
  Scenario: Editing the profile regenerates the overlay without waiting for the clock
    Given a profile "Ada Quill" with id "me" and body:
      """
      Runs the ops team.
      """
    When the agent calls "update" with:
      """
      {"ref": "profile/me", "title": "Ada Quill-Marsh"}
      """
    And the scheduler finishes its runs
    Then the last run of "profile-regen" field "status" is "success"
    And the vault file "Profile/me.distilled.md" contains "Leads the harbor work from the ops team."

  Scenario: With no profile yet the job does nothing
    When the scheduler ticks
    Then the last run of "profile-regen" field "result" matches:
      """
      {"distilled": false, "reason": "no_kernel"}
      """
    And the vault holds no "Profile/me.distilled.md"
