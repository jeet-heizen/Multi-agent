export type TokenPair = {
  accessToken: string;
  refreshToken: string;
};

export type UserPublic = {
  id: string;
  email: string;
  createdAt: string;
};

export type AuthResponse = {
  user: UserPublic;
  tokens: TokenPair;
};

