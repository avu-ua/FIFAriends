(() => {
  const table = document.querySelector("[data-rankings-table]");
  if (!table) {
    return;
  }

  const body = table.tBodies[0];
  const buttons = table.querySelectorAll("thead button[data-sort-key]");
  let activeKey = "";
  let direction = "ascending";

  const compareText = (left, right) =>
    left.localeCompare(right, document.documentElement.lang || "en", {
      sensitivity: "base",
    });

  buttons.forEach((button) => {
    button.addEventListener("click", () => {
      const key = button.dataset.sortKey;
      const type = button.dataset.sortType;
      direction =
        activeKey === key && direction === "ascending"
          ? "descending"
          : "ascending";
      activeKey = key;

      const rows = [...body.rows];
      rows.sort((leftRow, rightRow) => {
        const left = leftRow.dataset[key] || "";
        const right = rightRow.dataset[key] || "";
        const result =
          type === "number"
            ? Number(left) - Number(right)
            : compareText(left, right);
        return direction === "ascending" ? result : -result;
      });
      rows.forEach((row) => body.append(row));

      buttons.forEach((candidate) => {
        candidate.closest("th").setAttribute(
          "aria-sort",
          candidate === button ? direction : "none",
        );
      });
    });
  });
})();
