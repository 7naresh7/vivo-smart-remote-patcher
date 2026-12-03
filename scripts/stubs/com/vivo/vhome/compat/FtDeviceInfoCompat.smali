.class public Lcom/vivo/vhome/compat/FtDeviceInfoCompat;
.super Ljava/lang/Object;
.source "FtDeviceInfoCompat.java"


# direct methods
.method public constructor <init>()V
    .locals 0

    invoke-direct {p0}, Ljava/lang/Object;-><init>()V

    return-void
.end method

.method public static getDeviceType()Ljava/lang/String;
    .locals 1

    # Report a plain phone so responsive/tablet layout branches stay inactive.
    const-string v0, "phone"

    return-object v0
.end method
