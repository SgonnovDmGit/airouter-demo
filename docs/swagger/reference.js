SwaggerUIBundle({
  dom_id: "#swagger-ui",
  url: "./openapi.yaml",
  deepLinking: true,
  filter: true,
  docExpansion: "none",
  defaultModelsExpandDepth: -1,
  operationsSorter: "alpha",
  validatorUrl: null,
  supportedSubmitMethods: [],
  persistAuthorization: false,
  queryConfigEnabled: false,
  plugins: [() => ({
    wrapComponents: {
      authorizeBtn: () => () => null,
      authorizeOperationBtn: () => () => null,
    },
  })],
});
