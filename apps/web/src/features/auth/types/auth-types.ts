export type TokenPair = {
  accessToken: string;
  refreshToken: string;
};

export type UserPublic = {
  id: string;
  email: string;
  plan: string;
  credits: number;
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

