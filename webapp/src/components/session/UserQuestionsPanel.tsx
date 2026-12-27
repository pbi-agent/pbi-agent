import { useTranslation } from "react-i18next";
import { useEffect, useMemo, useRef, type FormEvent } from "react";
import { SendIcon } from "lucide-react";

import type { PendingUserQuestions, UserQuestionAnswer } from "../../types";
import { Badge } from "../ui/badge";
import { Card, CardContent, CardFooter, CardHeader } from "../ui/card";
import { Kbd } from "../ui/kbd";
import {
  Questionnaire,
  QuestionnaireActions,
  QuestionnaireChoice,
  QuestionnaireChoices,
  QuestionnaireError,
  QuestionnaireInput,
  QuestionnaireItem,
  QuestionnaireNext,
  QuestionnairePrevious,
  QuestionnaireProgress,
  QuestionnaireSubmit,
  QuestionnaireTitle,
} from "../ui/questionnaire";
import { SESSION_COLUMN_CLASS, SESSION_GUTTER_CLASS } from "./SessionHeading";

type PendingQuestion = PendingUserQuestions["questions"][number];

const SUGGESTION_INDEXES = [0, 1, 2] as const;

function choiceValue(index: number): string {
  return String(index);
}

function readAnswer(
  form: HTMLFormElement,
  question: PendingQuestion,
): UserQuestionAnswer | null {
  const name = CSS.escape(question.question_id);
  const checked = form.querySelector<HTMLInputElement>(
    `input[type="radio"][name="${name}"]:checked`,
  );
  if (checked) {
    const index = Number(checked.value);
    const suggestion = question.suggestions[index];
    if (suggestion === undefined || (index !== 0 && index !== 1 && index !== 2)) {
      return null;
    }
    return {
      question_id: question.question_id,
      answer: suggestion,
      selected_suggestion_index: index,
      custom: false,
      custom_note: null,
    };
  }
  // The freeform input only carries the item name while it is the active answer.
  const freeform = form.querySelector<HTMLInputElement>(
    `input[data-slot="questionnaire-input"][name="${name}"]`,
  );
  const text = freeform?.value.trim() ?? "";
  if (!text) return null;
  return {
    question_id: question.question_id,
    answer: text,
    selected_suggestion_index: null,
    custom: true,
    custom_note: null,
  };
}

export function UserQuestionsPanel({
  prompt,
  isSubmitting,
  errorMessage,
  onSubmit,
}: {
  prompt: PendingUserQuestions;
  isSubmitting: boolean;
  errorMessage: string | null;
  onSubmit: (answers: UserQuestionAnswer[]) => Promise<void> | void;
}) {
  const { t: msg } = useTranslation("ui");
  const formRef = useRef<HTMLFormElement>(null);
  const totalQuestions = prompt.questions.length;

  const items = useMemo(
    () =>
      prompt.questions.map((question) => ({
        name: question.question_id,
        required: true,
        choices: SUGGESTION_INDEXES.map((index) => ({ value: choiceValue(index) })),
      })),
    [prompt.questions],
  );

  // Focus the first answer of a newly arrived prompt so shortcuts and arrows work immediately.
  useEffect(() => {
    const frame = requestAnimationFrame(() => {
      formRef.current
        ?.querySelector<HTMLInputElement>("fieldset:not([hidden]) input[type=\"radio\"]")
        ?.focus();
    });
    return () => cancelAnimationFrame(frame);
  }, [prompt.prompt_id]);

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) return;
    const form = event.currentTarget;
    const answers: UserQuestionAnswer[] = [];
    for (const question of prompt.questions) {
      const answer = readAnswer(form, question);
      if (!answer) return;
      answers.push(answer);
    }
    void onSubmit(answers);
  };

  return (
    <div className={`shrink-0 animate-in pb-2 fade-in slide-in-from-bottom-2 ${SESSION_GUTTER_CLASS}`} data-user-questions-panel>
      <div className={SESSION_COLUMN_CLASS}>
        <Questionnaire
          key={prompt.prompt_id}
          ref={formRef}
          items={items}
          shortcuts="numbers"
          onSubmit={handleSubmit}
          aria-label={msg("session.assistantQuestions")}
        >
          <Card className="w-full">
            <CardHeader>
              <div className="flex min-w-0 items-center justify-between gap-3 text-xs text-muted-foreground">
                <span>{msg("session.assistantNeedsYourInput")}</span>
                {totalQuestions > 1 ? (
                  <QuestionnaireProgress
                    className="w-auto min-w-0 shrink-0"
                    render={(props, state) => <div {...props}>{state.current} {msg("common.of")} {state.total}</div>}
                  />
                ) : null}
              </div>
            </CardHeader>
            <CardContent>
              {prompt.questions.map((question) => (
                <QuestionnaireItem
                  key={question.question_id}
                  name={question.question_id}
                  required
                >
                  <QuestionnaireTitle>{question.question}</QuestionnaireTitle>
                  <QuestionnaireChoices>
                    {SUGGESTION_INDEXES.map((index) => (
                      <QuestionnaireChoice
                        key={index}
                        value={choiceValue(index)}
                        data-question-option=""
                      >
                        <span className="flex min-w-0 items-center justify-between gap-2">
                          <span className="min-w-0">{question.suggestions[index]}</span>
                          {index === question.recommended_suggestion_index ? (
                            <Badge variant="secondary" className="shrink-0">
                              {msg("session.recommended")}
                            </Badge>
                          ) : null}
                        </span>
                      </QuestionnaireChoice>
                    ))}
                    <QuestionnaireInput
                      aria-label={msg("session.anotherAnswer")}
                      placeholder={msg("session.orTypeYourOwnAnswer")}
                      autoComplete="off"
                    />
                  </QuestionnaireChoices>
                  <QuestionnaireError>
                    {msg("session.chooseASuggestionOrTypeYourOwn")}
                  </QuestionnaireError>
                </QuestionnaireItem>
              ))}
            </CardContent>
            <CardFooter className="flex-col items-stretch">
              {errorMessage ? (
                <p className="text-sm text-destructive" role="alert">
                  {errorMessage}
                </p>
              ) : null}
              <div className="flex items-center gap-4">
                <p className="flex shrink-0 items-center gap-x-4 text-xs text-muted-foreground max-sm:hidden">
                  <span className="flex items-center gap-1">
                    <Kbd>1</Kbd>
                    <Kbd>2</Kbd>
                    <Kbd>3</Kbd> {msg("session.choose")}
                  </span>
                  <span className="flex items-center gap-1">
                    <Kbd>↑</Kbd>
                    <Kbd>↓</Kbd> {msg("session.move")}
                  </span>
                  <span className="flex items-center gap-1">
                    <Kbd>Enter</Kbd> {msg("session.continueHint")}
                  </span>
                </p>
                <QuestionnaireActions>
                  <QuestionnairePrevious size="sm" className="justify-self-end">{msg("common.previous")}</QuestionnairePrevious>
                  <QuestionnaireNext size="sm">{msg("common.next")}</QuestionnaireNext>
                  <QuestionnaireSubmit size="sm" disabled={isSubmitting}>
                    <SendIcon data-icon="inline-start" />
                    {isSubmitting ? msg("session.sending") : msg("session.sendAnswers")}
                  </QuestionnaireSubmit>
                </QuestionnaireActions>
              </div>
            </CardFooter>
          </Card>
        </Questionnaire>
      </div>
    </div>
  );
}
