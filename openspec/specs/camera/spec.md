# camera Specification

## Purpose

How the town is framed and moved. Code: `frontend/v3/src/camera.js` (`CameraRig`),
`src/gestures.js` (`townFraming`, `townOverview`). Browser check:
`scripts/v3/framing_browser_check.py`.

## Requirements

### Requirement: The town fills the window, readably
At start the camera SHALL fill the window with the town (no empty margin of grass beyond the
border) at a zoom where a house is at least 96 screen px wide and a character at least 24 screen px
tall. The start zoom MUST be 0.5 or a whole number, so pixel art stays crisp (`pixelArt: true`).

#### Scenario: A laptop window
- **WHEN** the page opens in a 1440x900 window
- **THEN** houses and characters are readable without zooming and the zoom is a whole number

### Requirement: Pan, zoom and focus
A person SHALL pan by drag or keys, zoom with the wheel or `+`/`-` around the cursor, click a house
to fly to it, and press Esc or click the focused house to go back. On touch, one finger MUST pan
and two fingers MUST pinch-zoom.

#### Scenario: Leaving a focused house
- **WHEN** a house is focused and the person presses Esc
- **THEN** the camera returns to the town view

### Requirement: Labels stay readable
Name labels SHALL be readable at the start zoom (nameplate font 26 px) and MUST not cover the
character they name.

#### Scenario: Reading a name
- **WHEN** the page opens with three agents
- **THEN** each agent's name is readable next to its character
