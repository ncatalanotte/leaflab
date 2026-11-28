(function () {
  const binding = new Shiny.InputBinding();
  binding.find = scope => $(scope).find('input[type="datetime-local"]');
  binding.getValue = element => element.value;
  binding.subscribe = (element, callback) =>
    $(element).on("change.leaflabTime input.leaflabTime", () => callback(false));
  binding.unsubscribe = element => $(element).off(".leaflabTime");
  Shiny.inputBindings.register(binding, "leaflab.datetime");
})();
