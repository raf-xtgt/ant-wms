"use client";

import React, { createContext, useContext, useEffect, useState } from "react";
import { useRouter, usePathname } from "next/navigation";
import { authService } from "@/lib/api/service/auth_service";
import type { UserWithTenantResponse } from "@/lib/api/model";

interface AuthContextType {
  token: string | null;
  user: UserWithTenantResponse | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  login: (token: string, tenantGuid: string, user: UserWithTenantResponse) => void;
  logout: () => void;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<UserWithTenantResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    async function initAuth() {
      const storedToken = localStorage.getItem("ant_wms_token");
      if (storedToken) {
        try {
          // Set temporary token so the validation request has Authorization header
          setToken(storedToken);
          const profile = await authService.getMe();
          setUser(profile);
          setIsLoading(false);
          
          if (pathname === "/") {
            router.push("/floor-layout");
          }
        } catch (error) {
          console.error("Auth validation failed, clearing token", error);
          localStorage.removeItem("ant_wms_token");
          localStorage.removeItem("ant_wms_tenant_guid");
          setToken(null);
          setUser(null);
          setIsLoading(false);
          if (pathname !== "/") {
            router.push("/");
          }
        }
      } else {
        setIsLoading(false);
        if (pathname !== "/") {
          router.push("/");
        }
      }
    }

    initAuth();
  }, [router, pathname]);

  // Route guarding check when pathname changes
  useEffect(() => {
    if (!isLoading) {
      const storedToken = localStorage.getItem("ant_wms_token");
      if (!storedToken && pathname !== "/") {
        router.push("/");
      }
    }
  }, [pathname, isLoading, router]);

  const login = (newToken: string, newTenantGuid: string, newUser: UserWithTenantResponse) => {
    localStorage.setItem("ant_wms_token", newToken);
    localStorage.setItem("ant_wms_tenant_guid", newTenantGuid);
    setToken(newToken);
    setUser(newUser);
    router.push("/floor-layout");
  };

  const logout = () => {
    localStorage.removeItem("ant_wms_token");
    localStorage.removeItem("ant_wms_tenant_guid");
    setToken(null);
    setUser(null);
    router.push("/");
  };

  return (
    <AuthContext.Provider
      value={{
        token,
        user,
        isAuthenticated: !!token,
        isLoading,
        login,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return context;
}
