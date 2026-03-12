export type TokenPair = {
  accessToken: string;
  refreshToken: string;
};

export type UserPublic = {
  id: string;
  email: string;
  plan: string;
  balance: number;  // USD balance
  creditsResetAt: string;
  username: string | null;
  displayName: string | null;
  avatarUrl: string | null;
  timezone: string | null;
  createdAt: string;
};

export type AuthResponse = {
  user: UserPublic;
  tokens: TokenPair;
};

