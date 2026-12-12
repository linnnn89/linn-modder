import unittest
from candidate_contract import validate_intake
from test_candidate_contract import intake

class ExternalReferenceTests(unittest.TestCase):
 def test_reference_is_separate_from_clothing(self):
  doc=intake();doc['sources']['half']['externalReference']={'policy':'READONLY_REFERENCE_ONLY_NEVER_EXPORT','objects':['body'],'blend':{'path':'body.blend','sha256':'A'*64}}
  validate_intake(doc,False)
  doc['sources']['half']['externalReference']['objects']=['skirt']
  with self.assertRaisesRegex(ValueError,'reference object cannot be a clothing output'):validate_intake(doc,False)
 def test_reference_policy_cannot_request_source_changes(self):
  doc=intake();doc['sources']['half']['externalReference']={'policy':'REPLACE_SOURCE','objects':['body']}
  with self.assertRaisesRegex(ValueError,'unsupported external reference policy'):validate_intake(doc,False)
