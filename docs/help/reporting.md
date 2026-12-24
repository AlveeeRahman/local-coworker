# Reporting a problem

## A bug

1. Run `local-coworker report`. It prints Local Coworker version, the hardware class, what is installed, what the checks found and the end of the install log, with your home folder, account name, machine name and anything shaped like a key replaced.
2. Read it. Only you know what else in it is private.
3. [Open a bug report](https://github.com/AlveeeRahman/local-coworker/issues/new/choose) and paste it in, with the exact command you ran, what you expected and what happened.

Never post your `.env` file.

## A security problem

Anything that could be misused, such as a way to run code, read a key, or write outside the install folder, must not go in a public issue. Report it privately through the repository's **Security** tab: <https://github.com/AlveeeRahman/local-coworker/security/advisories/new>. Say which commit you looked at and how to reproduce it. See the [Security policy](../about/security-policy.md).

## A report from new hardware

Reports from machines other than the test host are the most useful contribution this project can receive. Include:

1. the output of `./install.sh --dry-run`, which changes nothing and shows what Local Coworker decided for your machine;
2. the output of `local-coworker hardware --json` (hardware and tool versions; read it before posting);
3. if you installed: the last 50 lines of `logs/install.log` in the install folder, and the output of `local-coworker doctor`;
4. what you expected and what happened.

See [Contributing](../about/contributing.md) for platforms that need testers, and how to contribute a measured launch profile.

## A problem with these docs

Each page ends with a link to open an issue about that page, or to edit it.
