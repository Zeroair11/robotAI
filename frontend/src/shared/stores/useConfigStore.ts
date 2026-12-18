import { create } from "zustand";
import { appConfig, fallbackPublicConfig } from "@/config/app.config";
import type { PublicSystemConfig } from "@/shared/types/api";

interface ConfigStore {
  config: PublicSystemConfig;
  loaded: boolean;
  syncFromBackend: () => Promise<void>;
}

export const useConfigStore = create<ConfigStore>((set, get) => ({
  config: fallbackPublicConfig,
  loaded: false,
  syncFromBackend: async () => {
    if (get().loaded) return;
    try {
      const resp = await fetch(`${appConfig.apiBaseUrl}/api/v1/system/public-config`);
      if (!resp.ok) return;
      const body = (await resp.json()) as { success?: boolean; data?: PublicSystemConfig };
      if (body.success && body.data) {
        set({ config: body.data, loaded: true });
      }
    } catch {
      // Keep fallback config until backend is reachable
    }
  },
}));
