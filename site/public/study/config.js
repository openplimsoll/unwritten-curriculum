// Where the study stores answers. Both values are public by design: the
// database accepts nothing without a valid invite link.
// While they are empty, invite links show "The study is not open yet".
// The demo (address ending in #demo) works without them and saves nothing.
//   url: the Supabase Project URL, e.g. https://abcdefgh.supabase.co
//   key: the Supabase anon / publishable key
// Never put the service role / secret key in this file.
window.STUDY_CONFIG = {
  url: '',
  key: '',
};
