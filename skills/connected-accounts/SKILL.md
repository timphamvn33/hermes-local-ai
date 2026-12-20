---
name: connected-accounts
description: "Use the user's GitHub, Gmail, YouTube or Facebook via the signed-in browser."
metadata:
  hermes:
    tags: [github, gmail, email, youtube, facebook, accounts, browser]
    related_skills: [browser-automation]
---

# Connected accounts

The user signed in to GitHub, Gmail, YouTube and Facebook in your browser (`browser_exec`) themselves.

- Open pages with `new_tab(url)` and read them with `js(...)`. You are already signed in.
- Never ask for, guess or type a password. If you land on a sign-in page, stop and tell the user to sign in from the app: Tools > Accounts > Log in.
- Clicking, typing, sending, posting or deleting shows the user an approval card first. Say what you are about to do before you do it.
- If a call is blocked or denied, do not try another way. Tell the user what happened.
- "turned off in the Hermes app" means the user switched that site off. Tell them; don't retry.

Direct URLs (faster than clicking around):
- Gmail inbox `https://mail.google.com/mail/u/0/#inbox`, search `https://mail.google.com/mail/u/0/#search/<words>`
- GitHub notifications `https://github.com/notifications`, issues `https://github.com/<owner>/<repo>/issues`
- YouTube search `https://www.youtube.com/results?search_query=<words>`, subscriptions `https://www.youtube.com/feed/subscriptions`
- Facebook home `https://www.facebook.com/`, notifications `https://www.facebook.com/notifications`
