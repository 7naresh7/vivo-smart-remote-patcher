.class public Lcom/vivo/framework/themeicon/ThemeIconManager;
.super Ljava/lang/Object;
.source "ThemeIconManager.java"


# static fields
.field private static sInstance:Lcom/vivo/framework/themeicon/ThemeIconManager;


# direct methods
.method public constructor <init>()V
    .locals 0

    invoke-direct {p0}, Ljava/lang/Object;-><init>()V

    return-void
.end method

.method public static getInstance()Lcom/vivo/framework/themeicon/ThemeIconManager;
    .locals 2

    sget-object v0, Lcom/vivo/framework/themeicon/ThemeIconManager;->sInstance:Lcom/vivo/framework/themeicon/ThemeIconManager;

    if-eqz v0, :cond_0

    sget-object v0, Lcom/vivo/framework/themeicon/ThemeIconManager;->sInstance:Lcom/vivo/framework/themeicon/ThemeIconManager;

    return-object v0

    :cond_0
    new-instance v0, Lcom/vivo/framework/themeicon/ThemeIconManager;

    invoke-direct {v0}, Lcom/vivo/framework/themeicon/ThemeIconManager;-><init>()V

    sput-object v0, Lcom/vivo/framework/themeicon/ThemeIconManager;->sInstance:Lcom/vivo/framework/themeicon/ThemeIconManager;

    return-object v0
.end method


# virtual methods
.method public getSystemFillet()I
    .locals 1

    const/4 v0, 0x0

    return v0
.end method

.method public getSystemFilletLevel()I
    .locals 1

    const/4 v0, 0x0

    return v0
.end method

.method public registerSystemFilletChangeListener(Lvivo/app/themeicon/SystemFilletListener;)Z
    .locals 1

    const/4 v0, 0x0

    return v0
.end method

.method public unregisterSystemFilletChangeListener(Lvivo/app/themeicon/SystemFilletListener;)Z
    .locals 1

    const/4 v0, 0x0

    return v0
.end method
