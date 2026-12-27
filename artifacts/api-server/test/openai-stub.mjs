// Test bundle only. Fail on any unplanned model call.
export default class TestModel {
  chat = {
    completions: {
      create: async (options, { signal }) => {
        if (globalThis.testAI) return globalThis.testAI(options, signal);
        if (!globalThis.testExtraction) throw Error("Unexpected AI request");
        return [
          {
            choices: [
              {
                delta: { content: JSON.stringify(globalThis.testExtraction) },
                finish_reason: "stop",
              },
            ],
          },
        ];
      },
    },
  };
}
