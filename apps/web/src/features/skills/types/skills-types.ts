export type SkillLocation = "bundled" | "user";

export type ScanStatus = "clean" | "suspicious" | "malicious";

export type ScanResult = {
  status: ScanStatus;
  findings: string[];
  scanner: string;
};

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

