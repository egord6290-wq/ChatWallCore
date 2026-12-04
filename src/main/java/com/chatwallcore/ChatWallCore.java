package com.chatwallcore;

/**
 * Entry point for the standalone ChatWallCore runtime.
 *
 * This class intentionally has no Android or Telegram dependencies yet.
 * Runtime adapters will be introduced after the plugin's actual host API
 * and lifecycle contracts have been inspected.
 */
public final class ChatWallCore {
    public static final String VERSION = "0.1.0";

    private static volatile boolean initialized;

    private ChatWallCore() {
    }

    /**
     * Initializes the core once. Safe to call repeatedly.
     *
     * @return true when the core is initialized
     */
    public static synchronized boolean initialize() {
        initialized = true;
        return initialized;
    }

    public static boolean isInitialized() {
        return initialized;
    }

    /**
     * Releases core-owned resources. Concrete engines will register their
     * cleanup here as they are ported.
     */
    public static synchronized void shutdown() {
        initialized = false;
    }
}
