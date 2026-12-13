---
name: stm32-offline-workstation
description: Use for STM32F103C8T6 SPL and Keil contest tasks, including requirements, local evidence lookup, netlists, PWM, capture, ADC, DMA, UART, and offline validation.
---

Use the selected workstation folder as your working directory. Start with README.md and knowledge/contest/README.md when there is a contest task. Work in the user's contest language. For teaching requests, explain where to write the change, why it works, and how the user can verify it.

1. List the scored requirements and pick the smallest demonstrable set. Write expected values and observable tests.
2. Before stating chip facts, run `py -X utf8 tools/agent_call.py lookup <short-keyword>`. Cite the local PDF page from actual returned results. Look up trigger group, timer width, RCC bus, DMA request, pins, and electrical limits as relevant. If a query returns no evidence, refine it once and record any remaining uncertainty.
3. For a natural-language circuit, name each signal, supply and reference node. Convert supported circuits to the input from examples/divider-rc.json or examples/opamp.json. Run the topology tool. Do not fill missing ratings or pin connections from habit. Use actual device conditions for input common mode and output swing.
4. Copy examples/demo-plan.json into the current task folder and edit it for the real hardware. Add selected calculations and resource claims, including shared timer timebase and DMA channels. Keep one combined .uvprojx. Reuse module sources only after checking their pin and ISR dependencies.
5. Work on a copy under work/. Run the commands from the workspace root. Use `py -X utf8 tools/quality.py <plan> --build` for the main gate. Inspect the returned build status, error and warning counts, AXF/HEX evidence, and independently listed pending requirements. Create a distinct run after substantive changes. Do not repeat an unchanged failed invocation.
6. Document source inspection, host data/function tests, actual Keil build, and physical observations as separate evidence. Hardware observation comes from the operator. Never claim calibration, timing, phase, or precision before actual measurement.
7. Use the local model and local tools. Do not browse, install dependencies, edit application settings, flash a device, write to the historical source folders, or send project data to a remote destination.

Report what was built, how to demonstrate it, which evidence passed, and the shortest remaining manual test. Keep references to local file paths, sections or pages.

Use tools/agent_call.py for deterministic operations; retain call IDs. For an error, inspect exit_code and repair the input once. Cite successful call IDs and the returned quantities, never treat a failed call as evidence. Use tools/agent_call.py modules to find reusable code.
