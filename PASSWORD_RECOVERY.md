# PhishGuard password recovery

## Local demonstration

The trusted local operator can reset an enabled account from an interactive terminal on the machine that runs PhishGuard. Start from the project directory with the usual Flask environment configured. The command prompts privately for the new password and confirmation.

```powershell
.\venv\Scripts\python.exe -m flask --app app reset-local-password
```

Use an authorized account only. This command writes the new password hash to the selected account, revokes that account’s existing sessions, and invalidates its outstanding recovery tokens. The account can then sign in with the new password. The command requires the existing `003_admin_roles` schema.

## Self-service by email

Configure these environment settings before starting Flask.

| Setting | Purpose |
| --- | --- |
| `PHISHGUARD_RESET_ORIGIN` | Trusted canonical HTTPS origin, for example `https://phishguard.example`. |
| `PHISHGUARD_SMTP_HOST` | Private mail relay that supports verified implicit TLS. |
| `PHISHGUARD_SMTP_PORT` | Optional implicit TLS port. Defaults to 465. |
| `PHISHGUARD_SMTP_FROM` | Sender address permitted by the mail relay. |
| `PHISHGUARD_SMTP_USERNAME` and `PHISHGUARD_SMTP_PASSWORD` | Supply both through an authorized local secret store or service configuration if the relay requires authentication. |

The web form sends a one-time private link with a 15-minute expiry. The reset page needs JavaScript to move the token into the password form. It removes the token from the address bar, and the browser omits URL fragments from HTTP request URLs. Configure the hosting stack to exclude password and token fields from request-body logging. Reset responses request no caching and no referrer.

If the relay is unconfigured, the web form directs users to the operator. If configured delivery fails, the same account-neutral response appears and the server records a generic failure. The operator fallback remains available. Recovery links issued by the earlier console workflow need to be replaced.
