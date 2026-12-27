package com.lexflow.pocket.stand;

import android.app.Activity;
import android.content.ClipData;
import android.content.Intent;
import android.graphics.BitmapFactory;
import android.net.Uri;
import android.os.Bundle;
import android.view.Gravity;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageView;
import java.io.IOException;
import java.io.InputStream;

/**
 * 测试用的聊天应用替身：显示一张编造的图片，点「分享图片」交给系统分享面板。
 *
 * 它和 LexFlow 不在一个进程，走的是真实的跨应用分享。测试包里没有 Kotlin 运行库，所以用 Java 写。
 */
public final class ChatActivity extends Activity {
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        String picture = getIntent().getStringExtra("picture");
        ImageView chat = new ImageView(this);
        chat.setScaleType(ImageView.ScaleType.FIT_START);
        try (InputStream file = getAssets().open(picture)) {
            chat.setImageBitmap(BitmapFactory.decodeStream(file));
        } catch (IOException missing) {
            throw new IllegalArgumentException(picture, missing);
        }
        Button share = new Button(this);
        share.setText("分享图片");
        share.setOnClickListener(button -> share(Uri.parse("content://com.lexflow.pocket.stand/" + picture)));
        FrameLayout page = new FrameLayout(this);
        page.setBackgroundColor(0xFFEDEDED);
        page.addView(chat, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        FrameLayout.LayoutParams corner = new FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.BOTTOM | Gravity.END);
        corner.setMargins(0, 0, 48, 180);
        page.addView(share, corner);
        setContentView(page);
    }

    private void share(Uri picture) {
        Intent send = new Intent(Intent.ACTION_SEND).setType(PictureProvider.typeOf(picture)).putExtra(Intent.EXTRA_STREAM, picture).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        send.setClipData(ClipData.newRawUri(null, picture));
        startActivity(Intent.createChooser(send, null));
    }
}
