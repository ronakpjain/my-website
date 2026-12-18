	.globl	__c_longjmp
	.tagtype	__c_longjmp i32
__c_longjmp:

	.globl	__wasm_throw_longjmp
	.type	__wasm_throw_longjmp,@function
__wasm_throw_longjmp:
	.functype	__wasm_throw_longjmp (i32) -> ()
	local.get	0
	throw	__c_longjmp
	end_function
