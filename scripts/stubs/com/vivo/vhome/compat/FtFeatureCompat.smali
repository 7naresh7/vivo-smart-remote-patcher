.class public Lcom/vivo/vhome/compat/FtFeatureCompat;
.super Ljava/lang/Object;
.source "FtFeatureCompat.java"


# direct methods
.method public constructor <init>()V
    .locals 0

    invoke-direct {p0}, Ljava/lang/Object;-><init>()V

    return-void
.end method

.method public static getFeatureAttribute(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    .locals 0

    # Original vivo API: per-feature attribute lookup.
    # On a non-vivo ROM no vivo feature is supported, so the caller-provided
    # default (p2) is always the correct answer.
    return-object p2
.end method

.method public static isFeatureSupport(Ljava/lang/String;)Z
    .locals 1

    # No vivo framework features exist on a non-vivo ROM.
    const/4 v0, 0x0

    return v0
.end method
