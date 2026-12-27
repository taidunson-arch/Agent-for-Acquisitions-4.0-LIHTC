// Test bundle only. Fail on any unplanned model call.
export default class TestModel {
  chat = {
    completions: {
      create: async () => {
        if (!globalThis.testExtraction) throw Error("Unexpected AI request");
        return {
          choices: [
            {
              message: { content: JSON.stringify(globalThis.testExtraction) },
              finish_reason: "stop",
            },
          ],
        };
      },
    },
  };
}
