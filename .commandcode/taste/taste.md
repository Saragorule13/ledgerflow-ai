# Taste

## Workflow

- Prefers a written plan and approval before implementation for sizable features; explicitly asks to "plan it" rather than have code written directly. Confidence: 0.85
- Demo/testing shortcuts that relax real validation must sit behind a single explicit opt-in setting that defaults to false and is hard-ignored outside local/demo environments — never reachable in production, audited when it fires, and always labelled as demo-only rather than baked in as a permanent relaxation. Confidence: 0.7

## Product

- Setup and configuration that real users perform must be completable inside the WhatsApp chat itself; never design a flow that tells the user to open the dashboard Settings page ("since this is gonna be in whatsapp we cant tell user to setup in settings"). Confidence: 0.75
