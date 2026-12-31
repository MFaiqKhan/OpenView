# Security

OpenView controls your mouse and keyboard, so safety problems matter more here than in most apps.

## Report a problem

Please **do not** open a public issue for a way to make OpenView act without asking you, leak something to a model or a web page, or reach files outside the folders you allowed. Use GitHub's private report instead: the **Security** tab of this repository, then **Report a vulnerability**.

Say what you asked OpenView to do, what was on the screen, and what it did. The session log helps (`openview log`, then `openview log SESSION`); remove anything private from it first.

## What counts

- A web page, file or window text that makes OpenView pay, send, delete, type a password or run a command without asking you.
- Text, pictures or file names reaching a model or a web page that should have been hidden (blacked-out windows, password fields).
- Changes outside the folders you allowed, or an undo that does not put files back.
- The phone link accepting someone who did not scan your pairing code.

Known, unfixed problems are listed in [KNOWN_ISSUES.md](../docs/KNOWN_ISSUES.md).
