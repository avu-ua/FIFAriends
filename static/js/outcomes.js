(() => {
  document.querySelectorAll("[data-outcome-toggle]").forEach((button) => {
    button.addEventListener("click", () => {
      const details = document.querySelectorAll(
        `[data-detail-group="${button.dataset.outcomeToggle}"]`
      );
      if (!details.length) {
        return;
      }
      const willOpen = details[0].hidden;
      details.forEach((detail) => {
        detail.hidden = !willOpen;
      });
      button.setAttribute("aria-expanded", String(willOpen));
    });
  });

  document.querySelectorAll("[data-outcome-dialog]").forEach((button) => {
    button.addEventListener("click", () => {
      const dialog = document.getElementById(button.dataset.outcomeDialog);
      if (dialog?.showModal) {
        dialog.showModal();
      }
    });
  });

  document.querySelectorAll(".outcome-dialog").forEach((dialog) => {
    dialog.querySelector("[data-dialog-close]")?.addEventListener("click", () => {
      dialog.close();
    });
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) {
        dialog.close();
      }
    });
  });

  const chartDialog = document.querySelector("[data-points-chart-dialog]");
  const chartDataElement = document.getElementById(
    "points-balance-chart-data"
  );
  const chartScroll = chartDialog?.querySelector("[data-points-chart-scroll]");
  const chartCanvas = chartDialog?.querySelector("[data-points-chart-canvas]");
  const chartSvg = chartDialog?.querySelector("[data-points-chart-svg]");
  const chartAxis = chartDialog?.querySelector("[data-points-chart-axis]");
  const chartFixtures = chartDialog?.querySelector(
    "[data-points-chart-fixtures]"
  );
  const chartLegend = chartDialog?.querySelector("[data-points-chart-legend]");
  const svgNamespace = "http://www.w3.org/2000/svg";
  const chartColors = [
    "#006b4b",
    "#d15b35",
    "#3577c7",
    "#9a58b5",
    "#c59018",
    "#168f9b",
    "#c1447a",
    "#667085",
    "#7a9635",
    "#8b5e3c",
  ];
  const chartLineStyles = [
    { dash: "", css: "solid" },
    { dash: "9 5", css: "dashed" },
    { dash: "2 5", css: "dotted" },
    { dash: "10 4 2 4", css: "dashed" },
  ];
  let chartData;
  let chartRendered = false;

  if (chartDataElement) {
    try {
      chartData = JSON.parse(chartDataElement.textContent);
    } catch {
      chartData = undefined;
    }
  }

  const createSvgElement = (name, attributes = {}) => {
    const element = document.createElementNS(svgNamespace, name);
    Object.entries(attributes).forEach(([key, value]) => {
      element.setAttribute(key, value);
    });
    return element;
  };

  const createFixtureFlag = (source) => {
    const flag = document.createElement("span");
    flag.className = "points-chart-fixture-flag";
    if (source) {
      const image = document.createElement("img");
      image.src = source;
      image.alt = "";
      image.loading = "lazy";
      image.referrerPolicy = "no-referrer";
      flag.append(image);
    }
    return flag;
  };

  const renderPointsChart = () => {
    if (
      chartRendered ||
      !chartData ||
      !chartCanvas ||
      !chartSvg ||
      !chartAxis ||
      !chartFixtures ||
      !chartLegend
    ) {
      return;
    }

    const matches = chartData.matches || [];
    const series = chartData.series || [];
    if (!matches.length || !series.length) {
      return;
    }

    const pointSpacing = 26;
    const left = 58;
    const right = 34;
    const top = 28;
    const plotHeight = 320;
    const fixtureHeight = 94;
    const width = Math.max(
      900,
      left + right + Math.max(matches.length - 1, 0) * pointSpacing
    );
    const svgHeight = top + plotHeight;
    chartCanvas.style.width = `${width}px`;
    chartCanvas.style.height = `${svgHeight + fixtureHeight}px`;
    chartSvg.setAttribute("viewBox", `0 0 ${width} ${svgHeight}`);
    chartSvg.setAttribute("width", width);
    chartSvg.setAttribute("height", svgHeight);
    chartAxis.setAttribute("viewBox", `0 0 ${left} ${svgHeight}`);
    chartAxis.setAttribute("width", left);
    chartAxis.setAttribute("height", svgHeight);

    const values = series.flatMap((item) => item.values);
    let minimum = Math.min(0, ...values);
    let maximum = Math.max(0, ...values);
    if (minimum === maximum) {
      minimum -= 100;
      maximum += 100;
    }
    minimum = Math.floor(minimum / 10) * 10;
    maximum = Math.ceil(maximum / 10) * 10;
    if (minimum === maximum) {
      minimum -= 10;
      maximum += 10;
    }
    const rawStep = (maximum - minimum) / 8;
    const step = Math.max(10, Math.ceil(rawStep / 10) * 10);
    const range = maximum - minimum || 1;
    const plotBottom = top + plotHeight;
    const xPosition = (index) =>
      matches.length === 1
        ? left
        : left + index * ((width - left - right) / (matches.length - 1));
    const yPosition = (value) =>
      top + ((maximum - value) / range) * plotHeight;

    chartSvg.replaceChildren();
    chartAxis.replaceChildren();
    chartFixtures.replaceChildren();
    chartLegend.replaceChildren();

    const zeroY = yPosition(0);
    chartSvg.append(
      createSvgElement("rect", {
        class: "points-chart-positive",
        x: left,
        y: top,
        width: width - left - right,
        height: Math.max(0, zeroY - top),
      }),
      createSvgElement("rect", {
        class: "points-chart-negative",
        x: left,
        y: zeroY,
        width: width - left - right,
        height: Math.max(0, plotBottom - zeroY),
      })
    );

    const axisLabel = createSvgElement("text", {
      class: "points-chart-y-title",
      x: 13,
      y: top + plotHeight / 2,
      transform: `rotate(-90 13 ${top + plotHeight / 2})`,
    });
    axisLabel.textContent = chartAxis.dataset.yAxisLabel;
    chartAxis.append(
      createSvgElement("line", {
        class: "points-chart-y-axis-line",
        x1: left - 1,
        x2: left - 1,
        y1: top,
        y2: plotBottom,
      }),
      axisLabel
    );

    for (let tick = minimum; tick <= maximum; tick += step) {
      const y = yPosition(tick);
      chartSvg.append(
        createSvgElement("line", {
          class: tick === 0 ? "points-chart-zero" : "points-chart-grid",
          x1: left,
          x2: width - right,
          y1: y,
          y2: y,
        })
      );
      const label = createSvgElement("text", {
        class: "points-chart-y-label",
        x: left - 10,
        y: y + 4,
      });
      label.textContent = tick;
      chartAxis.append(label);
    }

    matches.forEach((match, index) => {
      const x = xPosition(index);
      const gridLine = createSvgElement("line", {
        class: "points-chart-x-grid",
        "data-chart-match-index": index,
        x1: x,
        x2: x,
        y1: top,
        y2: plotBottom,
      });
      chartSvg.append(gridLine);

      const fixture = document.createElement("div");
      fixture.className = "points-chart-fixture";
      fixture.dataset.chartMatchIndex = index;
      fixture.tabIndex = 0;
      fixture.style.left = `${x}px`;
      fixture.style.top = `${svgHeight + 45}px`;
      fixture.append(createFixtureFlag(match.home.crest));

      const homeScore = document.createElement("span");
      homeScore.textContent = match.home.score;
      fixture.append(homeScore);

      const separator = document.createElement("span");
      separator.textContent = ":";
      fixture.append(separator);

      const awayScore = document.createElement("span");
      awayScore.textContent = match.away.score;
      fixture.append(awayScore);
      fixture.append(createFixtureFlag(match.away.crest));
      chartFixtures.append(fixture);
    });

    series.forEach((item, seriesIndex) => {
      const color = chartColors[seriesIndex % chartColors.length];
      const lineStyle =
        chartLineStyles[seriesIndex % chartLineStyles.length];
      const points = item.values.map(
        (value, index) => `${xPosition(index)},${yPosition(value)}`
      );
      const line = createSvgElement("polyline", {
        class: "points-chart-line",
        points: points.join(" "),
        stroke: color,
      });
      if (lineStyle.dash) {
        line.setAttribute("stroke-dasharray", lineStyle.dash);
      }
      chartSvg.append(line);
      item.values.forEach((value, index) => {
        const point = createSvgElement("circle", {
          class: "points-chart-point",
          cx: xPosition(index),
          cy: yPosition(value),
          fill: color,
          r: 3.5,
        });
        const title = createSvgElement("title");
        title.textContent = `${item.name}: ${value}`;
        point.append(title);
        chartSvg.append(point);
      });

      const legendItem = document.createElement("span");
      legendItem.className = "points-chart-legend-item";
      const swatch = document.createElement("span");
      swatch.className = "points-chart-legend-swatch";
      swatch.style.color = color;
      swatch.style.borderTopStyle = lineStyle.css;
      const name = document.createElement("span");
      name.textContent = item.name;
      legendItem.append(swatch, name);
      chartLegend.append(legendItem);
    });

    chartRendered = true;
  };

  const setActiveFixtureLine = (index, active) => {
    if (!chartSvg) {
      return;
    }
    const line = chartSvg.querySelector(
      `[data-chart-match-index="${index}"]`
    );
    line?.classList.toggle("points-chart-x-grid-active", active);
  };

  chartFixtures?.addEventListener("mouseover", (event) => {
    const fixture = event.target.closest("[data-chart-match-index]");
    if (fixture) {
      setActiveFixtureLine(fixture.dataset.chartMatchIndex, true);
    }
  });
  chartFixtures?.addEventListener("mouseout", (event) => {
    const fixture = event.target.closest("[data-chart-match-index]");
    if (fixture) {
      setActiveFixtureLine(fixture.dataset.chartMatchIndex, false);
    }
  });
  chartFixtures?.addEventListener("pointerdown", (event) => {
    const fixture = event.target.closest("[data-chart-match-index]");
    if (fixture) {
      setActiveFixtureLine(fixture.dataset.chartMatchIndex, true);
    }
  });
  ["pointerup", "pointercancel"].forEach((eventName) => {
    chartDialog?.addEventListener(eventName, () => {
      chartSvg
        ?.querySelectorAll(".points-chart-x-grid-active")
        .forEach((line) => line.classList.remove("points-chart-x-grid-active"));
    });
  });

  document.querySelectorAll("[data-points-chart-open]").forEach((trigger) => {
    trigger.addEventListener("click", () => {
      if (!chartDialog?.showModal) {
        return;
      }
      renderPointsChart();
      chartDialog.showModal();
      requestAnimationFrame(() => {
        if (chartScroll) {
          chartScroll.scrollLeft = chartScroll.scrollWidth;
        }
      });
    });
  });

  chartDialog
    ?.querySelector("[data-points-chart-close]")
    ?.addEventListener("click", () => chartDialog.close());
  chartDialog?.addEventListener("click", (event) => {
    if (event.target === chartDialog) {
      chartDialog.close();
    }
  });
})();
