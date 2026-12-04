package com.chatwallcore;
public final class ChatWallCore {
    public static final String VERSION="0.3.0";
    private static volatile boolean initialized;
    private ChatWallCore(){}
    public static synchronized boolean initialize(){initialized=true;return true;}
    public static boolean isInitialized(){return initialized;}
    public static VideoEngine createVideoEngine(){if(!initialized)initialize();return new VideoEngine();}
    public static synchronized void shutdown(){initialized=false;}
}
