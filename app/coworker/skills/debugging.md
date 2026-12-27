---
name: Debugging
when: something errors, crashes, fails a test, or behaves wrong; whenever you must find and fix a bug
---
Find the real cause, then fix it. Do not guess-and-change.

Method:
1. Reproduce. Run it (run_python / run_tests / look_at_page) and read the actual error, traceback and the line it points to. Do not assume.
2. Read the code around that line before changing anything. Understand what it is trying to do.
3. Form one hypothesis about the cause. Make the smallest change that would test it.
4. Run again. If fixed, confirm nothing else broke (run_tests). If not, revert the guess and form the next hypothesis from the new evidence.
5. For intermittent or unclear bugs, add a temporary print/log to see the real values, then remove it.
6. Fix the cause, not the symptom. If an error is swallowed, surface it first.
7. When done, run the full tests and say honestly what you verified and what you could not.

Avoid: changing many things at once, silencing errors, claiming a fix without running it, deleting a failing test to make it pass.

Example: a KeyError -> read the traceback's file:line, print the dict's keys right before it, see the key is missing because an earlier step named it differently, fix the name, re-run.
