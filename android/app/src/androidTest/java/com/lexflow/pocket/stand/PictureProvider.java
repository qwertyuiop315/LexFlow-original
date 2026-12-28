package com.lexflow.pocket.stand;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.res.AssetFileDescriptor;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.provider.OpenableColumns;
import java.io.FileNotFoundException;
import java.io.IOException;

/** 替聊天应用把图片交出去，只有被授权的应用读得到。 */
public final class PictureProvider extends ContentProvider {
    @Override
    public boolean onCreate() {
        return true;
    }

    static String typeOf(Uri picture) {
        return picture.toString().endsWith(".jpg") ? "image/jpeg" : "image/png";
    }

    @Override
    public String getType(Uri uri) {
        return typeOf(uri);
    }

    @Override
    public AssetFileDescriptor openAssetFile(Uri uri, String mode) throws FileNotFoundException {
        try {
            return getContext().getAssets().openFd(uri.getLastPathSegment());
        } catch (IOException missing) {
            throw new FileNotFoundException(uri.toString());
        }
    }

    @Override
    public Cursor query(Uri uri, String[] columns, String where, String[] values, String order) {
        MatrixCursor found = new MatrixCursor(new String[] {OpenableColumns.DISPLAY_NAME});
        found.addRow(new Object[] {uri.getLastPathSegment()});
        return found;
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        throw new UnsupportedOperationException();
    }

    @Override
    public int update(Uri uri, ContentValues values, String where, String[] args) {
        throw new UnsupportedOperationException();
    }

    @Override
    public int delete(Uri uri, String where, String[] args) {
        throw new UnsupportedOperationException();
    }
}
