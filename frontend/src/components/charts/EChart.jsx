import * as echarts from "echarts";
import { forwardRef, useEffect, useImperativeHandle, useRef } from "react";

/** Thin ECharts wrapper: renders an option, follows its container's size, exposes PNG export. */
const EChart = forwardRef(function EChart({ option, height = 280 }, ref) {
  const el = useRef(null);
  const chart = useRef(null);

  useEffect(() => {
    chart.current = echarts.init(el.current, null, { renderer: "canvas" });
    const ro = new ResizeObserver(() => chart.current?.resize());
    ro.observe(el.current);
    return () => {
      ro.disconnect();
      chart.current?.dispose();
    };
  }, []);

  useEffect(() => {
    if (option) chart.current?.setOption(option, true);
  }, [option]);

  useImperativeHandle(ref, () => ({
    png: () => chart.current?.getDataURL({ type: "png", pixelRatio: 2, backgroundColor: "#ffffff" }),
  }));

  return <div ref={el} style={{ height, width: "100%" }} />;
});

export default EChart;
