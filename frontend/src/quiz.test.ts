import { describe, expect, it } from "vitest";
import { allAnswered, firstTrack, scoreAnswers } from "./Quiz";
import { quizzes } from "./knowledge-data";

describe("quiz tracks", () => {
  it("has at least four tracks with seven well-formed questions each", () => {
    const tracks = Object.keys(quizzes);
    expect(tracks.length).toBeGreaterThanOrEqual(4);
    for (const track of tracks) {
      expect(quizzes[track]).toHaveLength(7);
      for (const question of quizzes[track]) {
        expect(question.options).toHaveLength(3);
        expect([0, 1, 2]).toContain(question.correct);
        expect(question.explanation.length).toBeGreaterThan(20);
      }
    }
  });

  it("starts on the first track", () => {
    expect(firstTrack).toBe("Plan Validity");
  });
});

describe("grading", () => {
  const questions = quizzes[firstTrack];
  const everyCorrect = Object.fromEntries(questions.map((question, index) => [index, question.correct]));

  it("gives full credit only for the answer key", () => {
    expect(scoreAnswers(questions, everyCorrect)).toBe(7);
  });

  it("gives no credit for a wrong answer", () => {
    const allWrong = Object.fromEntries(questions.map((question, index) => [index, (question.correct + 1) % 3]));
    expect(scoreAnswers(questions, allWrong)).toBe(0);
  });

  it("gives no credit for an unanswered question", () => {
    expect(scoreAnswers(questions, {})).toBe(0);
  });

  it("allows grading only when every question has an answer", () => {
    expect(allAnswered(questions, {})).toBe(false);
    expect(allAnswered(questions, everyCorrect)).toBe(true);
    const sixOfSeven = { ...everyCorrect };
    delete sixOfSeven[6];
    expect(allAnswered(questions, sixOfSeven)).toBe(false);
  });
});
