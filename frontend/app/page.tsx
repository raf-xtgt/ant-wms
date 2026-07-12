"use client";

import { useState } from "react";
import { useAuth } from "@/components/providers/auth-provider";
import { authService } from "@/lib/api/service/auth_service";
import { Button } from "@/components/ui/button";
import { Warehouse, Zap, Route, ShieldCheck, ArrowRight, Loader2 } from "lucide-react";

export default function LandingPage() {
  const { login } = useAuth();
  const [isConnecting, setIsConnecting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleGetStarted = async () => {
    setIsConnecting(true);
    setError(null);
    try {
      const response = await authService.setupTestTenant();
      login(response.access_token, response.tenant.guid, {
        ...response.user,
        active_tenant_guid: response.tenant.guid,
        active_role: "owner"
      });
    } catch (err: any) {
      console.error(err);
      setError(err.message || "Failed to set up test environment. Please verify the backend is running.");
      setIsConnecting(false);
    }
  };

  return (
    <div className="relative min-h-screen flex flex-col justify-between bg-gradient-to-br from-neutral-950 via-neutral-900 to-neutral-950 text-neutral-100 overflow-hidden">
      
      {/* Background Decorative Glows */}
      <div className="absolute top-[-10%] left-[-10%] w-[50%] h-[50%] rounded-full bg-primary/10 blur-[120px] pointer-events-none" />
      <div className="absolute bottom-[-10%] right-[-10%] w-[50%] h-[50%] rounded-full bg-indigo-500/10 blur-[120px] pointer-events-none" />

      {/* Header */}
      <header className="w-full max-w-7xl mx-auto px-6 py-6 flex items-center justify-between border-b border-neutral-800/40 backdrop-blur-md z-10">
        <div className="flex items-center gap-3">
          <div className="flex size-10 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-lg shadow-primary/20">
            <Warehouse className="size-5" />
          </div>
          <div className="flex flex-col">
            <span className="text-lg font-bold tracking-tight">Ant WMS</span>
            <span className="text-xs text-neutral-400 font-medium">Operations Console</span>
          </div>
        </div>
        <div className="text-xs text-neutral-400 bg-neutral-900 border border-neutral-800 rounded-full px-3 py-1.5 font-mono">
          Hackathon Edition v1.0.0
        </div>
      </header>

      {/* Hero Section */}
      <main className="flex-1 flex flex-col items-center justify-center px-6 py-16 text-center z-10 max-w-4xl mx-auto">
        <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-primary/10 border border-primary/20 text-xs font-semibold text-primary mb-6 animate-pulse">
          <Zap className="size-3.5 fill-current" />
          Frictionless Judge Access Enabled
        </div>
        
        <h1 className="text-4xl sm:text-6xl font-extrabold tracking-tight mb-6 bg-gradient-to-r from-white via-neutral-200 to-neutral-500 bg-clip-text text-transparent">
          Autonomous Warehouse Management System
        </h1>
        
        <p className="text-lg text-neutral-400 mb-10 max-w-2xl leading-relaxed">
          Unlock state-of-the-art warehouse visualization, inventory layout nodes management, and AI-optimized picking paths. 
          Perfect for hackathon evaluations.
        </p>

        {/* Call to Action Card */}
        <div className="w-full max-w-md p-8 rounded-2xl border border-neutral-800/80 bg-neutral-900/60 backdrop-blur-xl shadow-2xl relative group">
          <div className="absolute inset-0 rounded-2xl bg-gradient-to-r from-primary/10 to-indigo-500/10 opacity-0 group-hover:opacity-100 transition-opacity duration-500 pointer-events-none" />
          
          <h3 className="text-lg font-semibold mb-2">Instant Evaluation Sandbox</h3>
          <p className="text-xs text-neutral-400 mb-6">
            Clicking below automatically registers a judge workspace and starts a dedicated local test tenant.
          </p>

          <Button
            size="lg"
            onClick={handleGetStarted}
            disabled={isConnecting}
            className="w-full h-12 text-sm font-semibold rounded-xl bg-gradient-to-r from-primary to-indigo-600 hover:from-primary/95 hover:to-indigo-600/95 text-white shadow-lg shadow-primary/20 transition-all duration-200 flex items-center justify-center gap-2 group/btn"
          >
            {isConnecting ? (
              <>
                <Loader2 className="size-4 animate-spin text-white" />
                <span>Configuring Test Tenant...</span>
              </>
            ) : (
              <>
                <span>Get Started</span>
                <ArrowRight className="size-4 transition-transform duration-200 group-hover/btn:translate-x-1" />
              </>
            )}
          </Button>

          {error && (
            <div className="mt-4 p-3 rounded-lg border border-red-500/20 bg-red-500/10 text-red-400 text-xs font-medium">
              {error}
            </div>
          )}
        </div>

        {/* Feature Highlights */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-6 w-full max-w-3xl mt-20">
          <div className="p-5 rounded-xl border border-neutral-800/30 bg-neutral-900/30 text-left">
            <div className="size-8 rounded-lg bg-emerald-500/10 text-emerald-400 flex items-center justify-center mb-3">
              <Zap className="size-4" />
            </div>
            <h4 className="text-sm font-semibold text-neutral-200 mb-1">Instant Activation</h4>
            <p className="text-xs text-neutral-400 leading-normal">
              No forms, emails, or setup required. Single-click generation of fully authentic databases.
            </p>
          </div>
          
          <div className="p-5 rounded-xl border border-neutral-800/30 bg-neutral-900/30 text-left">
            <div className="size-8 rounded-lg bg-indigo-500/10 text-indigo-400 flex items-center justify-center mb-3">
              <Route className="size-4" />
            </div>
            <h4 className="text-sm font-semibold text-neutral-200 mb-1">Picking Optimization</h4>
            <p className="text-xs text-neutral-400 leading-normal">
              Visualize warehouse floors and execute real-time graph routing for inventory collections.
            </p>
          </div>

          <div className="p-5 rounded-xl border border-neutral-800/30 bg-neutral-900/30 text-left">
            <div className="size-8 rounded-lg bg-primary/10 text-primary flex items-center justify-center mb-3">
              <ShieldCheck className="size-4" />
            </div>
            <h4 className="text-sm font-semibold text-neutral-200 mb-1">Full Security Enclosure</h4>
            <p className="text-xs text-neutral-400 leading-normal">
              Isolate tenants using database link memberships, preparing the app for production-ready OAuth.
            </p>
          </div>
        </div>
      </main>

      {/* Footer */}
      <footer className="w-full max-w-7xl mx-auto px-6 py-6 text-center text-xs text-neutral-500 border-t border-neutral-800/20 z-10">
        <div>Build with DataHub: The Agent Hackathon — Ant WMS Project</div>
      </footer>
    </div>
  );
}
