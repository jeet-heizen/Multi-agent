import re
import unittest
from pathlib import Path


class TestUsageEventsSchema(unittest.TestCase):
    def test_prisma_schema_defines_usage_event_model(self) -> None:
        schema_path = next(
            (
                parent / "apps" / "api" / "prisma" / "schema.prisma"
                for parent in Path(__file__).resolve().parents
                if (parent / "apps" / "api" / "prisma" / "schema.prisma").is_file()
            ),
            None,
        )
        if schema_path is None:
            self.fail("Could not locate apps/api/prisma/schema.prisma")

        schema_text = schema_path.read_text(encoding="utf-8")
        usage_match = re.search(r"(?ms)^\s*model\s+UsageEvent\s*\{.*?^\s*\}", schema_text)
        match = usage_match
        if match is None:
            match = re.search(r"(?ms)^\s*model\s+TokenUsageLog\s*\{.*?^\s*\}", schema_text)

        self.assertIsNotNone(
            match, "Expected 'model UsageEvent { ... }' (or legacy TokenUsageLog) in Prisma schema"
        )

        if usage_match is not None:
            usage_block = usage_match.group(0)
            for required in (
                "kind",
                "status",
                "createdAt",
                "@@index([userId, kind, createdAt])",
                "@@index([userId, createdAt])",
                "@@index([kind, createdAt])",
                "@@index([targetType, targetId, createdAt])",
            ):
                self.assertIn(required, usage_block)


if __name__ == "__main__":
    unittest.main()
