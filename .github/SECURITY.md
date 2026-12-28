# Security Policy

## Reporting a Vulnerability

If you suspect you have found a security vulnerability, open a report using **Report a vulnerability** on the Security
tab of the repository it affects. If you're not sure which one, use
[`platform`](https://github.com/inertlabs/platform/security/advisories/new). Please don't report it in a public issue,
a pull request, or by email.

| Where you found it | Repository |
| --- | --- |
| Backend / API (`api.heliumedu.com`), including sign-in, calendar feeds, and Helium's emails | [`platform`](https://github.com/inertlabs/platform/security/advisories/new) |
| Web app (`app.heliumedu.com`), iOS, and Android | [`frontend`](https://github.com/inertlabs/frontend/security/advisories/new) |
| AI connector (`mcp.heliumedu.com`) | [`connector`](https://github.com/inertlabs/connector/security/advisories/new) |
| Marketing and support site (`www.heliumedu.com`) | [`www`](https://github.com/inertlabs/www/security/advisories/new) |
| Infra / deploy | [`infra`](https://github.com/inertlabs/infra/security/advisories/new) |

Found it on a self-hosted instance? Report a vulnerability in Helium's code the same way, in the repository the code is
in. The instance's own hosting and configuration are up to whoever runs it.

Please include a clear and concise description of what the vulnerability is, the steps to reproduce it, what an
attacker could do with it, and (if known) where it is exposed in the code and what best practices might apply to
patching it.

If the issue is confirmed, a patch will be released as soon as possible.

## Scope

Anything that exposes someone's data to another person, or lets someone into an account that isn't theirs, is always in
scope. These aren't, unless the report shows how they can be exploited against Helium:

- Missing security headers or cookie flags
- Email settings, such as SPF, DKIM, and DMARC
- Clickjacking on pages with no sensitive actions
- Rate limiting
- Self-XSS, or attacks that need an already-compromised device
- Software version numbers or banners
- Automated scanner output

## Bug Bounties

Helium is a passion project — free for everyone, so there are no bug bounties or payment for reports.
