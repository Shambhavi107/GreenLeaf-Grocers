const billItems = document.querySelector("#bill-items");
const itemTemplate = document.querySelector("#bill-item-template");
const addItemButton = document.querySelector("#add-item");

if (billItems && itemTemplate && addItemButton) {
  addItemButton.addEventListener("click", () => {
    billItems.append(itemTemplate.content.cloneNode(true));
  });

  billItems.addEventListener("click", (event) => {
    if (event.target.matches(".remove-item")) {
      event.target.closest(".bill-item").remove();
    }
  });
}
