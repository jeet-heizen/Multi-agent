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
  createdAt: string;
};

export type AuthResponse = {
  user: UserPublic;
  tokens: TokenPair;
};

