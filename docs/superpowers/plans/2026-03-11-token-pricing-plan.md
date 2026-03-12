# Token-Based USD Pricing Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace credit-based billing with direct USD token-based pricing. Users see USD balance instead of credits.

**Architecture:** Replace credit deduction with USD cost calculation. New balance_service.py handles USD balance management. Usage logging includes service cost margin. Frontend displays USD values.

**Tech Stack:** Python (FastAPI), Prisma, TypeScript (Next.js)

---

## Chunk 1: Backend - Settings & Schema

### Task 1: Update Settings

**Files:**
- Modify: `apps/api/app/core/settings.py:1-119`

- [ ] **Step 1: Add USD allowance and margin settings**

Add after PLAN_CREDITS definition (line ~24):
```python
PLAN_USD_ALLOWANCE: dict[str, float] = {"free": 10.0, "plus": 50.0, "pro": 100.0}

# Cost margin applied to LLM calls (0.10 = 10% margin)
COST_PER_CALL_MARGIN: float = 0.00
```

- [ ] **Step 2: Run to verify**

Check for syntax errors by running: `python -c "from app.core.settings import settings; print(settings.PLAN_USD_ALLOWANCE)"`

---

### Task 2: Create Balance Service

**Files:**
- Create: `apps/api/app/services/balance_service.py`

- [ ] **Step 1: Write balance_service.py**

```python
from datetime import datetime, timezone

from prisma.models import User

from app.core.settings import settings
from app.db.client import prisma
from app.services.usage_service import calculate_cost


def _same_month(a: datetime, b: datetime) -> bool:
    return a.year == b.year and a.month == b.month


async def check_and_reset_monthly(user: User) -> User:
    """Reset USD balance if the user's last reset was in a previous calendar month."""
    now = datetime.now(timezone.utc)
    reset_at = getattr(user, "creditsResetAt", None) or now
    if reset_at.tzinfo is None:
        reset_at = reset_at.replace(tzinfo=timezone.utc)

    plan = getattr(user, "plan", None) or "free"

    if getattr(user, "credits", None) is None or getattr(user, "creditsResetAt", None) is None:
        plan_usd = settings.PLAN_USD_ALLOWANCE.get(plan, 10.0)
        user = await prisma.user.update(
            where={"id": user.id},
            data={
                "plan": plan,
                "credits": plan_usd,
                "creditsResetAt": reset_at,
            },
        )
        return user

    if _same_month(reset_at, now):
        return user

    plan_usd = settings.PLAN_USD_ALLOWANCE.get(plan, 10.0)
    updated = await prisma.user.update(
        where={"id": user.id},
        data={"credits": plan_usd, "creditsResetAt": now},
    )
    await prisma.creditlog.create(
        data={
            "userId": user.id,
            "amount": plan_usd,
            "reason": "monthly_reset",
        }
    )
    return updated


async def deduct_cost(
    user_id: str,
    provider: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    conversation_id: str | None = None,
) -> None:
    """Deduct USD cost from user balance after an LLM call."""
    cost_cents = calculate_cost(
        provider=provider,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
    )
    
    total_cost_cents = cost_cents * (1 + settings.COST_PER_CALL_MARGIN)
    amount_dollars = total_cost_cents / 100.0
    
    await prisma.user.update(
        where={"id": user_id},
        data={"credits": {"decrement": amount_dollars}},
    )
    await prisma.creditlog.create(
        data={
            "userId": user_id,
            "conversationId": conversation_id,
            "amount": -amount_dollars,
            "reason": "llm_call",
        }
    )


async def admin_set_plan(user_id: str, plan: str) -> User:
    """Change a user's plan and reset their USD balance to the new allocation."""
    plan_usd = settings.PLAN_USD_ALLOWANCE.get(plan, 10.0)
    now = datetime.now(timezone.utc)
    updated = await prisma.user.update(
        where={"id": user_id},
        data={"plan": plan, "credits": plan_usd, "creditsResetAt": now},
    )
    await prisma.creditlog.create(
        data={
            "userId": user_id,
            "amount": plan_usd,
            "reason": "admin_adjustment",
        }
    )
    return updated


async def admin_set_balance(user_id: str, amount: float) -> User:
    """Directly set a user's USD balance."""
    updated = await prisma.user.update(
        where={"id": user_id},
        data={"credits": amount},
    )
    await prisma.creditlog.create(
        data={
            "userId": user_id,
            "amount": amount,
            "reason": "admin_adjustment",
        }
    )
    return updated
```

- [ ] **Step 2: Verify import works**

Run: `python -c "from app.services.balance_service import deduct_cost; print('OK')"`

---

## Chunk 2: Backend - Usage Service Updates

### Task 3: Update Usage Service

**Files:**
- Modify: `apps/api/app/services/usage_service.py:1-59`

- [ ] **Step 1: Update log_usage to include serviceCostCents**

```python
async def log_usage(
    *,
    user_id: str,
    provider: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    conversation_id: str | None,
    agent_id: str | None,
    reason: str,
) -> object:
    """Persist a TokenUsageLog record."""
    total_tokens = int(input_tokens) + int(output_tokens)
    cost_cents = calculate_cost(
        provider=provider,
        model=model,
        input_tokens=int(input_tokens),
        output_tokens=int(output_tokens),
    )
    service_cost_cents = cost_cents * settings.COST_PER_CALL_MARGIN
    
    log = await prisma.tokenusagelog.create(
        data={
            "userId": user_id,
            "conversationId": conversation_id,
            "agentId": agent_id,
            "provider": provider,
            "model": model,
            "inputTokens": int(input_tokens),
            "outputTokens": int(output_tokens),
            "totalTokens": total_tokens,
            "costCents": float(cost_cents),
            "serviceCostCents": float(service_cost_cents),
            "reason": reason,
            "createdAt": datetime.now(UTC),
        }
    )
    logging.debug(log)
    return log
```

- [ ] **Step 2: Verify syntax**

Run: `python -c "from app.services.usage_service import log_usage; print('OK')"`

---

### Task 4: Update User Schemas

**Files:**
- Modify: `apps/api/app/schemas/user.py:1-37`

- [ ] **Step 1: Add usdBalance field to schemas**

Update UserPublic and AdminUserPublic to include both credits (as USD) and a note about USD:

```python
class UserPublic(BaseModel):
    id: str
    email: EmailStr
    plan: str
    credits: float  # USD balance
    creditsResetAt: datetime
    username: str | None = None
    displayName: str | None = None
    avatarUrl: str | None = None
    timezone: str | None = None
    createdAt: datetime


class AdminUserPublic(BaseModel):
    id: str
    email: EmailStr
    plan: str
    credits: float  # USD balance
    creditsResetAt: datetime
    createdAt: datetime


class AdminUserUpdateRequest(BaseModel):
    plan: str | None = None
    credits: float | None = None  # USD amount
```

- [ ] **Step 2: Verify schemas compile**

Run: `python -c "from app.schemas.user import UserPublic, AdminUserPublic, AdminUserUpdateRequest; print('OK')"`

---

### Task 5: Update API Routes

**Files:**
- Modify: `apps/api/app/api/routes/conversations.py:33, 257-260, 371-395`

- [ ] **Step 1: Update imports**

Replace:
```python
from app.services.credit_service import check_and_reset_monthly, deduct_credit
```

With:
```python
from app.services.balance_service import check_and_reset_monthly
from app.services.usage_service import log_usage
```

- [ ] **Step 2: Update balance check logic**

Replace lines 257-260:
```python
    user = await check_and_reset_monthly(current_user)
    if user.credits <= 0:
        raise HTTPException(status_code=status.HTTP_402_PAYMENT_REQUIRED, detail="No credits remaining. Please upgrade your plan.")
```

With:
```python
    user = await check_and_reset_monthly(current_user)
    if user.credits <= 0:
        raise HTTPException(status_code=status.HTTP_402_PAYMENT_REQUIRED, detail="No USD balance remaining. Please upgrade your plan.")
```

- [ ] **Step 3: Replace deduct_credit with deduct_cost in streaming logic**

Replace the deduct_credit call and log_usage logic (lines 371-395):

```python
            await deduct_credit(user_id=current_user.id, amount=1, conversation_id=conversation_id)

            try:
                for totals in chat_usage.grouped().values():
                    await log_usage(
                        user_id=current_user.id,
                        provider=totals.provider,
                        model=totals.model,
                        input_tokens=totals.input_tokens,
                        output_tokens=totals.output_tokens,
                        conversation_id=conversation_id,
                        agent_id=agent_id,
                        reason="chat",
                    )
                for totals in reviewer_usage.grouped().values():
                    await log_usage(
                        user_id=current_user.id,
                        provider=totals.provider,
                        model=totals.model,
                        input_tokens=totals.input_tokens,
                        output_tokens=totals.output_tokens,
                        conversation_id=conversation_id,
                        agent_id=agent_id,
                        reason="reviewer",
                    )
            except Exception:
                logger.exception("Failed to log token usage for chat")
```

With:
```python
            try:
                for totals in chat_usage.grouped().values():
                    from app.services.balance_service import deduct_cost
                    await deduct_cost(
                        user_id=current_user.id,
                        provider=totals.provider,
                        model=totals.model,
                        input_tokens=totals.input_tokens,
                        output_tokens=totals.output_tokens,
                        conversation_id=conversation_id,
                    )
                    await log_usage(
                        user_id=current_user.id,
                        provider=totals.provider,
                        model=totals.model,
                        input_tokens=totals.input_tokens,
                        output_tokens=totals.output_tokens,
                        conversation_id=conversation_id,
                        agent_id=agent_id,
                        reason="chat",
                    )
                for totals in reviewer_usage.grouped().values():
                    await deduct_cost(
                        user_id=current_user.id,
                        provider=totals.provider,
                        model=totals.model,
                        input_tokens=totals.input_tokens,
                        output_tokens=totals.output_tokens,
                        conversation_id=conversation_id,
                    )
                    await log_usage(
                        user_id=current_user.id,
                        provider=totals.provider,
                        model=totals.model,
                        input_tokens=totals.input_tokens,
                        output_tokens=totals.output_tokens,
                        conversation_id=conversation_id,
                        agent_id=agent_id,
                        reason="reviewer",
                    )
            except Exception:
                logger.exception("Failed to log token usage for chat")
```

- [ ] **Step 4: Verify routes compile**

Run: `python -c "from app.api.routes.conversations import router; print('OK')"`

---

### Task 6: Update Usage API Schema

**Files:**
- Modify: `apps/api/app/schemas/user_usage.py:40-52`

- [ ] **Step 1: Add serviceCostCents to TokenUsageLogPublicUser**

```python
class TokenUsageLogPublicUser(BaseModel):
    id: str
    category: str
    provider: str
    model: str
    inputTokens: int
    outputTokens: int
    totalTokens: int
    costCents: float
    serviceCostCents: float = 0.0  # Margin portion
    createdAt: datetime
    conversationId: str | None = None
    agentId: str | None = None
```

- [ ] **Step 2: Verify schema compiles**

Run: `python -c "from app.schemas.user_usage import TokenUsageLogPublicUser; print('OK')"`

---

### Task 7: Update Usage Route to Return serviceCostCents

**Files:**
- Modify: `apps/api/app/api/routes/usage.py:241-256`

- [ ] **Step 1: Update TokenUsageLogPublicUser creation**

In the `get_usage_details` function, add serviceCostCents to the returned object:

```python
    public = [
        TokenUsageLogPublicUser(
            id=l.id,
            category=str(getattr(l, "reason", None) or "unknown"),
            provider=l.provider,
            model=l.model,
            inputTokens=int(getattr(l, "inputTokens", 0) or 0),
            outputTokens=int(getattr(l, "outputTokens", 0) or 0),
            totalTokens=int(getattr(l, "totalTokens", 0) or 0),
            costCents=float(getattr(l, "costCents", 0.0) or 0.0),
            serviceCostCents=float(getattr(l, "serviceCostCents", 0.0) or 0.0),
            createdAt=l.createdAt,
            conversationId=getattr(l, "conversationId", None),
            agentId=getattr(l, "agentId", None),
        )
        for l in logs
    ]
```

- [ ] **Step 2: Verify route compiles**

Run: `python -c "from app.api.routes.usage import router; print('OK')"`

---

## Chunk 3: Frontend Updates

### Task 8: Update Frontend Types

**Files:**
- Modify: `apps/web/src/features/auth/types/auth-types.ts:1-19`
- Modify: `apps/web/src/features/admin/api/admin-api.ts:1-80`

- [ ] **Step 1: Update auth-types.ts**

```typescript
export type UserPublic = {
  id: string;
  email: string;
  plan: string;
  credits: number;  // Now represents USD balance
  creditsResetAt: string;
  createdAt: string;
};
```

- [ ] **Step 2: Update admin-api.ts**

Update the AdminUser type to use float for credits:

```typescript
export type AdminUser = {
  // ... existing fields
  credits: number;  // USD balance
  creditsResetAt: string;
};

export type AdminUserUpdateRequest = {
  plan?: string;
  credits?: number;  // USD amount
};
```

---

### Task 9: Update Sidebar Display

**Files:**
- Modify: `apps/web/src/components/app-sidebar.tsx:70-170`

- [ ] **Step 1: Update credit display to USD**

Replace credit display logic:
```tsx
const credits = state.status === "authenticated" ? state.user.credits : null;
const creditPct = credits !== null ? Math.max(0, Math.min(100, (credits / maxCredits) * 100)) : 0;

// Display as USD
{credits !== null && (
  <div className="...">
    <div className="text-sm font-medium">
      ${credits.toFixed(2)} USD
    </div>
    <div className="text-xs text-muted-foreground">
      / ${maxCredits.toFixed(2)} USD
    </div>
    <div className="...">
      <div
        className="h-2 rounded-full bg-primary transition-all"
        style={{ width: `${creditPct}%` }}
      />
    </div>
    <span className="text-xs text-muted-foreground">
      ${(maxCredits - credits).toFixed(2)} remaining
    </span>
  </div>
)}
```

- [ ] **Step 2: Verify build**

Run: `cd apps/web && npm run build` (or check for TypeScript errors)

---

### Task 10: Update Settings Page

**Files:**
- Modify: `apps/web/src/app/(app)/settings/page.tsx:90-170`

- [ ] **Step 1: Update credit display to USD**

Replace credit-related display with USD values:

```tsx
const userCredits = user?.credits ?? 0;  // Now USD
const maxCredits = PLAN_CREDITS[user?.plan || "free"];  // Keep for backward compat or use PLAN_USD
const creditPct = Math.max(0, Math.min(100, (userCredits / maxCredits) * 100));

// Display as USD
<span className="text-muted-foreground"> / ${maxCredits.toFixed(2)} USD</span>

// Show USD remaining
<div className="text-sm">
  ${userCredits.toFixed(2)} USD remaining
</div>

// Show plan allowance in USD
<div className="text-muted-foreground">${PLAN_USD_ALLOWANCE[p]?.toFixed(2)}/mo USD allowance</div>
```

Note: Add PLAN_USD_ALLOWANCE constant to match backend:
```typescript
const PLAN_USD_ALLOWANCE: Record<string, number> = {
  free: 10.0,
  plus: 50.0,
  pro: 100.0,
};
```

---

### Task 11: Update Admin Page

**Files:**
- Modify: `apps/web/src/app/(app)/admin/page.tsx:60-150`

- [ ] **Step 1: Update credits display and input**

Replace credit display with USD:

```tsx
// Display as USD
<td className="px-4 py-2">${u.credits.toFixed(2)}</td>

// Input as USD
setEditCredits(String(u.credits.toFixed(2)));
const parsedCredits = parseFloat(editCredits);
```

---

## Summary

**Backend Changes:**
- Settings: Added PLAN_USD_ALLOWANCE and COST_PER_CALL_MARGIN
- New balance_service.py: Manages USD balance deduction with margin
- usage_service.py: Added serviceCostCents to log_usage
- user.py schemas: Changed credits to float (USD)
- conversations.py: Replaced deduct_credit with deduct_cost
- usage.py routes: Return serviceCostCents in API responses

**Frontend Changes:**
- Types: Updated to reflect USD values
- Sidebar: Shows USD balance instead of credits
- Settings page: Shows USD values
- Admin page: Shows USD values

**Database:**
- credits field: Now stores USD amounts (existing data preserved, treated as USD)
- TokenUsageLog: Add serviceCostCents column (nullable, defaults to 0)
