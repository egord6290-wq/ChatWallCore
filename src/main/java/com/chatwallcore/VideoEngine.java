package com.chatwallcore;

import java.lang.reflect.InvocationHandler;
import java.lang.reflect.Method;
import java.lang.reflect.Proxy;

/** Creates and owns Android MediaPlayer + Surface without compile-time Android dependencies. */
public final class VideoEngine {
    public static final int IDLE=0, PREPARING=1, READY=2, PLAYING=3, PAUSED=4, ERROR=5, RELEASED=6;
    private Object player, surface;
    private boolean active=true, prepared, rendering;
    private int state=IDLE, videoWidth, videoHeight;
    private long generation;

    private synchronized boolean isCurrentCallback(long token, Object expectedPlayer) {
        return generation == token && player == expectedPlayer && state != RELEASED && state != ERROR;
    }

    private Object guardedListener(String type, final Object delegate,
            final long token, final Object expectedPlayer) throws Exception {
        if (delegate == null) return null;
        final Class<?> listenerClass = Class.forName(type);
        return Proxy.newProxyInstance(listenerClass.getClassLoader(),
                new Class<?>[]{listenerClass}, new InvocationHandler() {
            public Object invoke(Object proxy, Method method, Object[] args) throws Throwable {
                if (!isCurrentCallback(token, expectedPlayer)) {
                    return method.getReturnType() == boolean.class ? Boolean.TRUE : null;
                }
                try {
                    return method.invoke(delegate, args);
                } catch (java.lang.reflect.InvocationTargetException e) {
                    throw e.getCause();
                }
            }
        });
    }

    public synchronized boolean createSession(String path,Object texture,Object preparedListener,
            Object sizeListener,Object errorListener,float volume) {
        release();
        try {
            Class<?> textureClass=Class.forName("android.graphics.SurfaceTexture");
            Class<?> surfaceClass=Class.forName("android.view.Surface");
            Object newSurface=surfaceClass.getConstructor(textureClass).newInstance(texture);
            Class<?> mpClass=Class.forName("android.media.MediaPlayer");
            Object mp=mpClass.getConstructor().newInstance();
            invoke(mp,"setSurface",new Class<?>[]{surfaceClass},new Object[]{newSurface});
            invoke(mp,"setDataSource",new Class<?>[]{String.class},new Object[]{path});
            invoke(mp,"setLooping",new Class<?>[]{boolean.class},new Object[]{Boolean.TRUE});
            invoke(mp,"setVolume",new Class<?>[]{float.class,float.class},
                    new Object[]{Float.valueOf(volume),Float.valueOf(volume)});
            player=mp; surface=newSurface; active=true; prepared=false; rendering=false;
            videoWidth=videoHeight=0; state=PREPARING;
            final long callbackGeneration = ++generation;
            setListener(mp,"setOnPreparedListener","android.media.MediaPlayer$OnPreparedListener",
                    guardedListener("android.media.MediaPlayer$OnPreparedListener", preparedListener, callbackGeneration, mp));
            setListener(mp,"setOnVideoSizeChangedListener","android.media.MediaPlayer$OnVideoSizeChangedListener",
                    guardedListener("android.media.MediaPlayer$OnVideoSizeChangedListener", sizeListener, callbackGeneration, mp));
            setListener(mp,"setOnErrorListener","android.media.MediaPlayer$OnErrorListener",
                    guardedListener("android.media.MediaPlayer$OnErrorListener", errorListener, callbackGeneration, mp));
            invoke(mp,"prepareAsync",new Class<?>[0],new Object[0]);
            return true;
        } catch(Throwable failure) {
            state=ERROR; releaseObjects(); return false;
        }
    }

    private static void setListener(Object mp,String method,String type,Object listener) throws Exception {
        invoke(mp,method,new Class<?>[]{Class.forName(type)},new Object[]{listener});
    }
    public synchronized Object getPlayer(){return player;}
    public synchronized Object getSurface(){return surface;}
    public synchronized long getGeneration(){return generation;}
    public synchronized boolean onPrepared(int w,int h){
        if(player==null || state==RELEASED || state==ERROR)return false; videoWidth=Math.max(0,w); videoHeight=Math.max(0,h);
        prepared=true; state=READY; return !active || start();
    }
    public synchronized boolean start(){
        if(player==null||!prepared||!active)return false;
        try { Object p=invoke(player,"isPlaying",new Class<?>[0],new Object[0]);
            if(!Boolean.TRUE.equals(p))invoke(player,"start",new Class<?>[0],new Object[0]);
            rendering=true;state=PLAYING;return true;
        } catch(Throwable e){rendering=false;state=ERROR;return false;}
    }
    public synchronized void pause(){
        active=false;
        if(player!=null&&prepared)try{
            if(Boolean.TRUE.equals(invoke(player,"isPlaying",new Class<?>[0],new Object[0])))
                invoke(player,"pause",new Class<?>[0],new Object[0]);
        }catch(Throwable ignored){}
        rendering=false;if(state!=RELEASED)state=PAUSED;
    }
    public synchronized boolean resume(){active=true;return start();}
    public synchronized void markError(){rendering=false;prepared=false;active=false;state=ERROR;}
    public synchronized void release(){
        generation++;releaseObjects();prepared=false;rendering=false;active=false;state=RELEASED;
    }
    private void releaseObjects(){
        Object old=player, oldSurface=surface;player=null;surface=null;
        if(old!=null){
            try{setListener(old,"setOnPreparedListener","android.media.MediaPlayer$OnPreparedListener",null);}catch(Throwable ignored){}
            try{setListener(old,"setOnVideoSizeChangedListener","android.media.MediaPlayer$OnVideoSizeChangedListener",null);}catch(Throwable ignored){}
            try{setListener(old,"setOnErrorListener","android.media.MediaPlayer$OnErrorListener",null);}catch(Throwable ignored){}
            try{invoke(old,"release",new Class<?>[0],new Object[0]);}catch(Throwable ignored){}
        }
        if(oldSurface!=null)try{invoke(oldSurface,"release",new Class<?>[0],new Object[0]);}catch(Throwable ignored){}
    }
    public synchronized boolean isPrepared(){return prepared;}
    public synchronized boolean isRendering(){return rendering;}
    public synchronized boolean isActive(){return active;}
    public synchronized int getState(){return state;}
    public synchronized int getVideoWidth(){return videoWidth;}
    public synchronized int getVideoHeight(){return videoHeight;}
    private static Object invoke(Object target,String name,Class<?>[] types,Object[] args)throws Exception{
        Method m=target.getClass().getMethod(name,types);return m.invoke(target,args);
    }
}
