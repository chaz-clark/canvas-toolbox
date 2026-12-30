# A new question bank from the course folder

**Read this when** the instructor wants a new Classic question bank, or a quiz group that draws
from one.

**First, is a bank needed?** For versions of a question in one quiz, a group holding its own
questions is simpler: [question-groups.md](question-groups.md). A bank is for questions that
several quizzes share.

1. Write the bank as `canvas-copy/question_banks/<name>.bank.xml` (#1115), in the form below.
2. `canvas_refresh.py --status` names the new bank and its questions. Tell the instructor, and
   get their yes.
3. Update Canvas. The bank is made and read back question by question, and the file becomes
   Canvas's own version. From then on, editing it fixes the bank as for any bank file.
4. To draw from it, add a group to the quiz's questions file and update again:
   `{"name": "Versions", "pick_count": 1, "question_points": 1, "bank": "Week 3 versions"}`.
   When both are waiting, one update makes the bank first.

```xml
<?xml version="1.0" encoding="UTF-8"?>
<questestinterop xmlns="http://www.imsglobal.org/xsd/ims_qtiasiv1p2">
<objectbank ident="bank">
<qtimetadata><qtimetadatafield><fieldlabel>bank_title</fieldlabel><fieldentry>Week 3 versions</fieldentry></qtimetadatafield></qtimetadata>
<item ident="q1" title="Version A">
  <itemmetadata><qtimetadata>
    <qtimetadatafield><fieldlabel>question_type</fieldlabel><fieldentry>file_upload_question</fieldentry></qtimetadatafield>
    <qtimetadatafield><fieldlabel>points_possible</fieldlabel><fieldentry>1</fieldentry></qtimetadatafield>
  </qtimetadata></itemmetadata>
  <presentation>
    <material><mattext texttype="text/html">&lt;p&gt;Upload your notebook for version A.&lt;/p&gt;</mattext></material>
  </presentation>
  <resprocessing>
    <outcomes><decvar maxvalue="100" minvalue="0" varname="SCORE" vartype="Decimal"/></outcomes>
  </resprocessing>
</item>
<item ident="q2" title="The mean">
  <itemmetadata><qtimetadata>
    <qtimetadatafield><fieldlabel>question_type</fieldlabel><fieldentry>true_false_question</fieldentry></qtimetadatafield>
    <qtimetadatafield><fieldlabel>points_possible</fieldlabel><fieldentry>1</fieldentry></qtimetadatafield>
  </qtimetadata></itemmetadata>
  <presentation>
    <material><mattext texttype="text/html">&lt;p&gt;The mean is never changed by one value.&lt;/p&gt;</mattext></material>
    <response_lid ident="response1" rcardinality="Single"><render_choice>
      <response_label ident="1001"><material><mattext texttype="text/plain">True</mattext></material></response_label>
      <response_label ident="1002"><material><mattext texttype="text/plain">False</mattext></material></response_label>
    </render_choice></response_lid>
  </presentation>
  <resprocessing>
    <outcomes><decvar maxvalue="100" minvalue="0" varname="SCORE" vartype="Decimal"/></outcomes>
    <respcondition continue="No"><conditionvar><varequal respident="response1">1002</varequal></conditionvar><setvar action="Set" varname="SCORE">100</setvar></respcondition>
  </resprocessing>
</item>
</objectbank>
</questestinterop>
```

- An essay question is written like the file upload one, with `essay_question`. In a multiple
  choice question, add a `response_label` for each choice, and put the right one's `ident` in
  `varequal`.
- For any other type, copy a question of that type from a bank file Canvas wrote (`canvas_sync.py
  --pull-banks`), if the course has one. The read-back names any question that didn't come through
  as written.
- HTML in a question's text is escaped (`&lt;p&gt;`), with no CDATA and no comments. Each `item` has its own `ident`.
- To start from a copy of an existing bank file, change its `bank_title` and take out the
  `bank_context_uuid` field. A file that has it is a bank Canvas already wrote, never a new one.
- The bank's name must be new in the course. The bank is this course's: the Blueprint and
  Course Sections don't get it.
