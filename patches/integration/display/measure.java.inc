        android.util.DisplayMetrics dm = new android.util.DisplayMetrics();
        d.getRealMetrics(dm);
        int swpx = Math.min(dm.widthPixels, dm.heightPixels);
        int swdp = dm.density > 0 ? (int) (swpx / dm.density) : 0;
        return new int[] {w, h, o, top, sides, bottom, root.getResources().getDisplayMetrics().densityDpi, swpx, swdp, dm.densityDpi};
