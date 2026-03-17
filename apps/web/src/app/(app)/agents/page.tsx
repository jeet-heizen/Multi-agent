"use client";

import Link from "next/link";
import { Mail } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

const agents = [
  {
    href: "/agents/gmail",
    icon: Mail,
    title: "Gmail Agent",
    description: "Configure auto-labeling, auto-drafting, and follow-up automation for your Gmail inbox.",
  },
];

export default function AgentsPage() {
  return (
    <div className="p-6 max-w-4xl mx-auto">
      <h1 className="text-2xl font-bold mb-1">Agents</h1>
      <p className="text-muted-foreground mb-6 text-sm">
        Connect and configure AI-powered service agents for your productivity tools.
      </p>
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {agents.map((agent) => (
          <Link key={agent.href} href={agent.href}>
            <Card className="h-full cursor-pointer border-border hover:border-primary/40 hover:shadow-sm transition-all">
              <CardHeader className="pb-2">
                <div className="flex items-center gap-3">
                  <div className="flex size-9 items-center justify-center rounded-lg bg-primary/10">
                    <agent.icon className="size-5 text-primary" />
                  </div>
                  <CardTitle className="text-base">{agent.title}</CardTitle>
                </div>
              </CardHeader>
              <CardContent>
                <CardDescription className="text-sm leading-relaxed">
                  {agent.description}
                </CardDescription>
              </CardContent>
            </Card>
          </Link>
        ))}
      </div>
    </div>
  );
}
