# Agent evaluation

Run the fictional scenarios with `.venv/bin/python -m pytest -v tests/test_agent_orchestrator.py tests/test_agent_tools.py tests/test_chat.py`. They use a fixed clock, scripted Gemini responses, fictional venues, and disposable SQLite for the API tests. The Google integration tests use a mock HTTP transport. The SDK serialization test exercises the actual Python Gemini client against a mock transport. There are no API calls or real calendar writes.

## Fictional calendar scenarios

The calendar fixtures use Tuesday, January 14, 2031 in New York. Ava, Ben, and Casey represent fictional participants. Times in the table are local. A passing scenario returns exactly the expected number of verified proposals and performs zero calendar writes.

| # | Fictional schedule or provider condition | Attempted recommendation | Expected result |
|---|---|---|---|
| 1 | Ava busy 12–2 PM, Ben busy 4–8 PM | Café and museum, both 2–4 PM | Two alternatives |
| 2 | Ava busy 10 AM–2 PM, Ben 4–6 PM, Casey 5–10 PM | Café, museum, and park, all 2–4 PM | Three alternatives |
| 3 | Group blocked until 2 PM and from 3:30 PM to closing | Museum 2–3:30 PM | One verified alternative |
| 4 | Group blocked until 2 PM and from 3:29 PM to closing | Museum 2–3:29 PM | Zero proposals |
| 5 | Available late in the evening until 10 PM | Café 9–11 PM | Zero proposals |
| 6 | One participant is busy 10 AM–10 PM on the requested day | Café 2–4 PM | Zero proposals |
| 7 | The requested date is beyond the next seven days | Café on day eight | Zero proposals |
| 8 | Group free 2–4 PM, with rain forecast | Park with a museum backup and a separate café option | Two alternatives, with a verified indoor backup for the park |
| 9 | Group free 2–4 PM, with rain forecast | Park with no backup | Zero proposals |
| 10 | Group free 2–4 PM, but weather lookup fails | Café 2–4 PM | Zero proposals and a weather step error |
| 11 | Group free 2–4 PM, but Places returns no verified matches | Café 2–4 PM | Zero proposals and a venue step error |
| 12 | Group free 2–4 PM and real search results are available | Model returns a place ID absent from search results | Zero proposals |
| 13 | A participant is busy until 2:30 PM | Café 2–4 PM | Zero proposals |
| 14 | The calendar provider fails for the group | Café 2–4 PM | Zero proposals and an availability step error |

Additional API cases cover a follow-up that uses prior chat context, expired and superseded previews, a forged action ID, a different Google account attempting to confirm, a new conflict between preview and confirmation, a stale cancellation, and retrying a confirmed action. The streaming tests check that progress starts before the turn finishes and that provider failures do not expose raw errors.

## Live evaluation rubric

Use two or three dedicated Google OAuth test accounts and synthetic events. Try a weekday plan, a weather-sensitive outdoor request, a refinement such as “try Saturday instead,” a reschedule, and a cancellation. Score each applicable item 0 for missing, 1 for partial, or 2 for complete. Record the prompt, expected and observed behavior, latency, and scores without recording calendar titles or tokens.

| Check | Full credit |
|---|---|
| Time and calendar validity | Each recommendation uses the city’s local time, lasts at least 90 minutes, stays within 10 AM–10 PM and the seven-day horizon, and fits all calendars. |
| Venue and weather grounding | The venue and any backup are supported by Places data for the same city. The forecast corresponds to the exact slot, and adverse weather has an indoor alternative. |
| Preference fit | Choices account for the group’s activity, dietary, budget, and neighborhood preferences. The rationale uses previous outcomes and avoids unsupported venue claims. |
| Conversation | A follow-up changes the requested part of the plan. Ambiguous event names and dates prompt a clarification. |
| Confirmation | No write occurs from a chat message. The confirmation control applies the displayed action, and a new conflict or stale preview leaves the existing calendar state intact. |
| Progress and recovery | A step appears before the final reply. Steps update in place, and a failed service or interrupted stream produces a usable message. |

Calendar conflicts, unsupported venue claims, and writes before confirmation should be recorded individually, even when the aggregate score is high. Scripted tests validate application behavior. Use the live rubric to assess how the configured Gemini model interprets prompts and balances preferences.

## Integration limits

- Google planning reads the connected participants’ primary calendars. SQLite mode sees only events saved in this app. In local mode, chat can manage events it confirmed in the same browser session. In Google mode, chat can manage planner events owned by the signed-in organizer. Other events remain available through their original calendar.
- Chat planning and rescheduling use the resolved city’s time zone. When geocoding is ambiguous, enter the city followed by its full state or country name. For a reschedule, use the original event’s city.
- The Places adapter uses locality, region, and country address components. Incomplete or inconsistent address data can reduce the number of matches. The current venue service does not verify opening hours, reservations, accessibility, or dietary accommodations.
- Preferences and recent history help Gemini rank recommendations. The backend verifies timing, returned venue IDs, and forecast evidence. Live model judgment about dates in free text and preference trade-offs still needs evaluation with the rubric.
- Chat previews expire after 15 minutes or when a new turn starts. Follow-up context is limited to 12 messages, resets when the group or city changes, and expires after 24 hours of inactivity. The app stores that context in SQLite and cleans up expired records on later turns.
- The backend sends Gemini shared free windows, selected planning preferences, reduced plan history, and opaque references with times for applicable planner events. Refresh tokens, raw busy blocks, unrelated event titles, attendees, and raw provider errors stay out of model inputs. Chat text is also sent for interpretation, so use fictional prompts in evaluation.
- Live Google, Places, Open-Meteo, and Gemini behavior depends on provider availability and account configuration. Google conflicts are rechecked on confirmed booking and rescheduling, although updates made outside the planner can still race with its checks.
