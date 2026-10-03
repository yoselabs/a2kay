## ADDED Requirements

### Requirement: The menu stays responsive while the daemon starts

The menu-bar app SHALL run the supervisor's blocking calls (start, supervise, restart) off the main thread, one at a time, and SHALL paint the menu from the daemon's state on every tick; Quit SHALL work while a start is in progress.

#### Scenario: A cold index does not freeze the menu
- **GIVEN** a vault whose serve child takes minutes to come up
- **THEN** the menu shows `starting…` at once, and Quit stops the child and exits

#### Scenario: Calls do not pile up
- **GIVEN** a start still running
- **WHEN** the tick asks to supervise
- **THEN** that supervise is dropped, not queued behind the start
