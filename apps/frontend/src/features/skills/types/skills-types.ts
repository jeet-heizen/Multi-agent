export type SkillLocation = "bundled" | "user";

export type SkillPublic = {
  name: string;
  description: string;
  location: SkillLocation;
  enabled: boolean;
  eligible: boolean;
  ineligibilityReasons: string[];
  userInvocable: boolean;
  disableModelInvocation: boolean;
  commandDispatch: string | null;
  commandTool: string | null;
};

