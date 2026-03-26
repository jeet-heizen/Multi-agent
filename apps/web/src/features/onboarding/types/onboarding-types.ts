export type OnboardingQuestion = {
  question: string;
  options: string[];
  done: boolean;
};

export type EventTypeInfo = {
  title: string;
  slug: string;
  durationMinutes: number;
  bookingUrl: string;
};

export type CalendarSetupResult = {
  username: string;
  eventTypes: EventTypeInfo[];
};

export type WorkflowRecommendation = {
  id: string;
  name: string;
  description: string;
  category: string;
  requiresGoogle: boolean;
};

export type WorkflowRecommendationsResponse = {
  workflows: WorkflowRecommendation[];
};

export type GoogleStatus = {
  connected: boolean;
  connectUrl: string;
};

export type OnboardingStatus = {
  step: number;
  answers: Record<string, string>;
  completed: boolean;
};
