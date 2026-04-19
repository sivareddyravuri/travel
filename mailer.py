"""
Voyager Travel Planner — Email OTP Mailer
Supports Gmail SMTP, generic SMTP, and console fallback (dev mode)
"""
import os
import smtplib
import time
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

# ── Config from environment ────────────────────────────────────────────────
SMTP_HOST  = os.environ.get("SMTP_HOST",  "smtp.gmail.com")
SMTP_PORT  = int(os.environ.get("SMTP_PORT", "587"))         # 587=STARTTLS  465=SSL
SMTP_USER  = os.environ.get("SMTP_USER",  "")               # your Gmail address
SMTP_PASS  = os.environ.get("SMTP_PASS",  "")               # Gmail App Password
SMTP_FROM  = os.environ.get("SMTP_FROM",  SMTP_USER)        # "From" address
FROM_NAME  = os.environ.get("FROM_NAME",  "Voyager Travel") # "From" display name
USE_SSL    = os.environ.get("SMTP_SSL",   "false").lower() == "true"  # true for port 465

EMAIL_ENABLED = bool(SMTP_USER and SMTP_PASS)


# ── HTML email template ────────────────────────────────────────────────────

def _html_body(otp: str, purpose: str, name: str = "") -> str:
    greeting = f"Hi {name}," if name else "Hello,"
    action   = "create your account" if purpose == "signup" else "sign in to your account"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1.0"/>
<title>Voyager — Verification Code</title>
</head>
<body style="margin:0;padding:0;background:#f0f4f8;font-family:'Segoe UI',Arial,sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#f0f4f8;padding:40px 0;">
    <tr><td align="center">
      <table width="520" cellpadding="0" cellspacing="0"
             style="background:#ffffff;border-radius:16px;overflow:hidden;
                    box-shadow:0 4px 24px rgba(0,0,0,0.10);max-width:520px;width:100%;">

        <!-- Header -->
        <tr>
          <td style="background:linear-gradient(135deg,#0d1b3e 0%,#1a3a72 100%);
                     padding:32px 40px;text-align:center;">
            <div style="font-size:28px;font-weight:700;color:#ffffff;letter-spacing:1px;">
              V<span style="color:#f5a623;">O</span>YAGER
            </div>
            <div style="font-size:13px;color:rgba(255,255,255,0.65);margin-top:4px;">
              Intelligent Travel Planning
            </div>
          </td>
        </tr>

        <!-- Body -->
        <tr>
          <td style="padding:40px 40px 24px;">
            <p style="font-size:15px;color:#111827;margin:0 0 8px;font-weight:500;">
              {greeting}
            </p>
            <p style="font-size:14px;color:#6b7280;line-height:1.65;margin:0 0 32px;">
              Use the code below to {action}. This code expires in
              <strong style="color:#111827;">10 minutes</strong> and can only be used once.
            </p>

            <!-- OTP box -->
            <div style="background:#f8faff;border:2px dashed #1a6bcc;border-radius:12px;
                        padding:28px 20px;text-align:center;margin-bottom:32px;">
              <div style="font-size:11px;font-weight:600;color:#6b7280;
                          text-transform:uppercase;letter-spacing:2px;margin-bottom:12px;">
                Verification Code
              </div>
              <div style="font-size:44px;font-weight:800;color:#0d1b3e;
                          letter-spacing:14px;font-family:'Courier New',monospace;">
                {otp}
              </div>
            </div>

            <p style="font-size:13px;color:#9ca3af;line-height:1.6;margin:0 0 8px;">
              If you didn't request this code, you can safely ignore this email —
              someone may have entered your email address by mistake.
            </p>
            <p style="font-size:13px;color:#9ca3af;margin:0;">
              <strong style="color:#6b7280;">Never share this code</strong> with anyone.
              Voyager will never ask for your code by phone or chat.
            </p>
          </td>
        </tr>

        <!-- Divider -->
        <tr>
          <td style="padding:0 40px;">
            <hr style="border:none;border-top:1px solid #f3f4f6;margin:0;" />
          </td>
        </tr>

        <!-- Footer -->
        <tr>
          <td style="padding:24px 40px 32px;text-align:center;">
            <p style="font-size:12px;color:#9ca3af;margin:0;">
              © 2026 Voyager Travel Planner &nbsp;·&nbsp;
              <a href="#" style="color:#1a6bcc;text-decoration:none;">Unsubscribe</a>
            </p>
          </td>
        </tr>

      </table>
    </td></tr>
  </table>
</body>
</html>"""


def _plain_body(otp: str, purpose: str, name: str = "") -> str:
    greeting = f"Hi {name}," if name else "Hello,"
    action   = "create your account" if purpose == "signup" else "sign in"
    return f"""{greeting}

Your Voyager verification code to {action}:

  {otp}

This code expires in 10 minutes and can only be used once.

If you didn't request this, please ignore this email.

— Voyager Travel Planner
"""


# ── Core send function ────────────────────────────────────────────────────────

def send_otp(to_email: str, otp: str, purpose: str = "login", name: str = "", retries: int = 2) -> bool:
    """
    Send an OTP email. Returns True on success, False on failure.
    Falls back to console logging if SMTP is not configured.
    """
    if not EMAIL_ENABLED:
        _console_fallback(to_email, otp, purpose)
        return True   # treat console log as "success" in dev mode

    subject = (
        f"Voyager — {otp} is your verification code"
        if purpose == "login"
        else f"Voyager — Confirm your email to get started"
    )

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = f"{FROM_NAME} <{SMTP_FROM}>"
    msg["To"]      = to_email
    msg["X-Mailer"] = "Voyager-Mailer/1.0"

    msg.attach(MIMEText(_plain_body(otp, purpose, name), "plain", "utf-8"))
    msg.attach(MIMEText(_html_body(otp, purpose, name),  "html",  "utf-8"))

    last_err = None
    for attempt in range(retries + 1):
        try:
            if USE_SSL:
                # Port 465 — direct SSL
                with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=15) as server:
                    server.login(SMTP_USER, SMTP_PASS)
                    server.sendmail(SMTP_FROM, [to_email], msg.as_string())
            else:
                # Port 587 — STARTTLS (Gmail default)
                with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as server:
                    server.ehlo()
                    server.starttls()
                    server.ehlo()
                    server.login(SMTP_USER, SMTP_PASS)
                    server.sendmail(SMTP_FROM, [to_email], msg.as_string())

            print(f"[Mailer] ✅ OTP sent to {to_email} (attempt {attempt+1})", flush=True)
            return True

        except smtplib.SMTPAuthenticationError:
            print("[Mailer] ❌ SMTP Authentication failed — check SMTP_USER / SMTP_PASS", flush=True)
            _console_fallback(to_email, otp, purpose)
            return False   # no point retrying auth errors

        except smtplib.SMTPRecipientsRefused:
            print(f"[Mailer] ❌ Recipient refused: {to_email}", flush=True)
            return False

        except Exception as e:
            last_err = e
            print(f"[Mailer] ⚠️  Attempt {attempt+1} failed: {e}", flush=True)
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))

    # All retries exhausted — fall back to console so dev can still test
    print(f"[Mailer] ❌ All attempts failed. Last error: {last_err}", flush=True)
    _console_fallback(to_email, otp, purpose)
    return False


def _console_fallback(email: str, otp: str, purpose: str):
    """Always print OTP to server console (dev / fallback mode)."""
    print(f"\n  {'='*52}")
    print(f"  📧  OTP [{purpose.upper()}]  →  {email}")
    print(f"      CODE: {otp}")
    print(f"      (SMTP not configured — code shown here only)")
    print(f"  {'='*52}\n", flush=True)


# ── Config status helper ──────────────────────────────────────────────────────

def config_status() -> dict:
    return {
        "email_enabled": EMAIL_ENABLED,
        "smtp_host":     SMTP_HOST,
        "smtp_port":     SMTP_PORT,
        "smtp_user":     SMTP_USER[:4] + "***" if SMTP_USER else "(not set)",
        "use_ssl":       USE_SSL,
        "from_name":     FROM_NAME,
    }
