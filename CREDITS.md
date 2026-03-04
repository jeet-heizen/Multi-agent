# Credits System

## Plans

| Plan | Credits / Month |
|------|----------------|
| Free | 100 |
| Plus | 1,000 |
| Pro  | 5,000 |

Every new user starts on the **Free** plan with 100 credits.

---

## How Credits Are Consumed

**1 credit = 1 AI assistant message**

A credit is deducted each time the AI produces a response in a conversation. This includes:

- A direct answer from the main agent
- A response after the agent uses tools (web search, code execution, Gmail, etc.)
- A response after the agent delegates to a sub-agent

What does **not** cost a credit:
- Sending a user message
- Viewing conversation history
- Creating/editing agents, workflows, tools
- Any read-only operations

### Example

| Action | Credits Used |
|--------|-------------|
| You send "summarize this" → AI replies | 1 |
| You send "search the web and tell me..." → AI uses search tool, then replies | 1 |
| You send 5 messages in one session, AI replies to each | 5 |

---

## Monthly Reset

Credits reset automatically at the start of each new calendar month.

- The reset is triggered on your **first chat run** of the new month
- Credits are restored to your current plan's full allocation
- Unused credits from the previous month do **not** carry over

**Example:** If you're on Plus (1,000 credits) and used 300 in March, you start April with 1,000 again — not 700.

---

## What Happens When Credits Run Out

When your credit balance reaches **0**, the next chat run returns an error:

> `402 Payment Required — No credits remaining. Please upgrade your plan.`

You will not lose your message — simply ask an admin to top up your credits or upgrade your plan to continue.

---

## Admin Controls

Admins (via the **Admin → Users** panel) can:

- **Change plan** — instantly resets credits to the new plan's allocation
- **Set credits manually** — override the credit balance to any number (useful for granting bonus credits)

Every credit change is logged in the database (`CreditLog`) with a reason:

| Reason | When |
|--------|------|
| `ai_message` | 1 credit deducted after each AI reply |
| `monthly_reset` | Credits refilled at the start of a new month |
| `admin_adjustment` | Admin manually changed plan or credit balance |

---

## Summary

```
New month starts
  └─ credits reset to plan maximum

User sends message → AI replies
  └─ 1 credit deducted

credits == 0
  └─ chat blocked until admin tops up or next month reset
```
